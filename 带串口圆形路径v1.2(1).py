# 导入必要的模块
from maix import image, camera, display, app, time, uart, nn
import math
import cv2
import numpy as np
import struct

# ------------------ 配置与常量定义 ------------------

# 串口通信常量
UART_DEVICE = "/dev/ttyS0" # 根据实际连接的串口修改
UART_BAUDRATE = 115200
UART_SEND_EN = True

# YOLO 目标检测配置
YOLO_MODEL_PATHS = [
    "/root/models/maixhub/293484/model_293484.mud",
    "/root/models/model_293484.mud",
    "model_293484.mud",
]
YOLO_CONF_THRESHOLD = 0.5
YOLO_IOU_THRESHOLD = 0.45
YOLO_TARGET_LABEL = "矩形"

# YOLO 框内四角检测配置
ROI_EXPAND_PIXELS = 8
MIN_QUAD_AREA_RATIO = 0.20
APPROX_EPSILON_RATIOS = [0.02, 0.03, 0.04]
ADAPTIVE_BLOCK_SIZE = 31
ADAPTIVE_C = 8

# 纸张实际尺寸与虚拟圆半径 (cm)
PAPER_WIDTH_CM = 17.4
PAPER_HEIGHT_CM = 26.0
CIRCLE_RADIUS_CM = 6.0
PROJECTED_CIRCLE_STEP_DEG = 30

# ------------------ 核心类定义 ------------------

class VisionTracker:
    def __init__(self):
        # 硬件初始化
        self.detector = self._load_yolo_model()
        self.frame_width = self.detector.input_width()
        self.frame_height = self.detector.input_height()
        self.cam = camera.Camera(self.frame_width, self.frame_height, self.detector.input_format())
        self.disp = display.Display()
        self.uart = uart.UART(UART_DEVICE, UART_BAUDRATE)

        # --- 圆形轨迹相关参数 ---
        self.circle_point_angle = 0      # 圆上点的当前角度(0-360)
        self.angle_increment = 1         # 每次发送点后角度增加量 (360度 / 360个点 = 1度/点)
        self.point_send_interval = 42    # 发送点的时间间隔(ms)。(15.12秒 * 1000ms/s) / 360个点 ≈ 42ms/点
        self.last_point_send_time = 0    # 上次发送点的时间戳
        
        # --- 用于存储当前点的位置 ---
        self.current_point_x = self.frame_width // 2
        self.current_point_y = self.frame_height // 2

    def _load_yolo_model(self):
        last_error = None
        for model_path in YOLO_MODEL_PATHS:
            try:
                print(f"Trying YOLO model: {model_path}")
                return nn.YOLOv5(model=model_path, dual_buff=True)
            except Exception as e:
                last_error = e
                print(f"Could not load YOLO model: {model_path}")

        print(f"Error: YOLO model not found. Tried: {YOLO_MODEL_PATHS}")
        raise last_error

    # --- 与 track.py 一致的数据发送函数 ---
    def send_tracking(self, dx, dy, detected):
        dx = int(dx) if detected else 0
        dy = int(dy) if detected else 0
        payload = struct.pack("<hh", dx, dy) + (b'\x01' if detected else b'\x00')
        checksum = 0xAA
        for b in payload:
            checksum ^= b
        self.uart.write(b'\xAA' + payload + bytes([checksum]))

    def send_tracking_point(self, x, y, detected):
        center_x, center_y = self.frame_width // 2, self.frame_height // 2
        self.send_tracking(x - center_x, y - center_y, detected)

    def _is_target_object(self, obj):
        if YOLO_TARGET_LABEL is None:
            return True
        return self.detector.labels[obj.class_id] == YOLO_TARGET_LABEL

    def _select_best_yolo_object(self, objs):
        best = None
        for obj in objs:
            if not self._is_target_object(obj):
                continue
            if best is None:
                best = obj
                continue
            if obj.score > best.score:
                best = obj
            elif obj.score == best.score and obj.w * obj.h > best.w * best.h:
                best = obj
        return best

    def _expanded_roi(self, obj):
        x = max(0, obj.x - ROI_EXPAND_PIXELS)
        y = max(0, obj.y - ROI_EXPAND_PIXELS)
        x2 = min(self.frame_width, obj.x + obj.w + ROI_EXPAND_PIXELS)
        y2 = min(self.frame_height, obj.y + obj.h + ROI_EXPAND_PIXELS)
        return x, y, x2 - x, y2 - y

    def _order_points(self, points):
        pts = np.array(points, dtype=np.float32).reshape(4, 2)
        ordered = np.zeros((4, 2), dtype=np.float32)

        point_sum = pts.sum(axis=1)
        ordered[0] = pts[np.argmin(point_sum)] # top-left
        ordered[2] = pts[np.argmax(point_sum)] # bottom-right

        point_diff = np.diff(pts, axis=1).reshape(4)
        ordered[1] = pts[np.argmin(point_diff)] # top-right
        ordered[3] = pts[np.argmax(point_diff)] # bottom-left
        return ordered

    def _find_quad_in_roi(self, img_cv, roi):
        roi_x, roi_y, roi_w, roi_h = roi
        if roi_w <= 0 or roi_h <= 0:
            return None

        crop = img_cv[roi_y:roi_y + roi_h, roi_x:roi_x + roi_w]
        gray = cv2.cvtColor(crop, cv2.COLOR_RGB2GRAY)
        blur = cv2.GaussianBlur(gray, (5, 5), 0)
        binary = cv2.adaptiveThreshold(
            blur,
            255,
            cv2.ADAPTIVE_THRESH_MEAN_C,
            cv2.THRESH_BINARY_INV,
            ADAPTIVE_BLOCK_SIZE,
            ADAPTIVE_C,
        )

        contours, _ = cv2.findContours(binary, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        best_quad = None
        best_area = 0
        min_area = roi_w * roi_h * MIN_QUAD_AREA_RATIO

        for contour in contours:
            area = cv2.contourArea(contour)
            if area < min_area:
                continue

            perimeter = cv2.arcLength(contour, True)
            for epsilon_ratio in APPROX_EPSILON_RATIOS:
                approx = cv2.approxPolyDP(contour, epsilon_ratio * perimeter, True)
                if len(approx) != 4:
                    continue
                if area > best_area:
                    quad = approx.reshape(4, 2).astype(np.float32)
                    quad[:, 0] += roi_x
                    quad[:, 1] += roi_y
                    best_quad = quad
                    best_area = area
                break

        if best_quad is None:
            return None
        return self._order_points(best_quad)

    def _point_distance(self, p1, p2):
        return math.sqrt((p1[0] - p2[0]) ** 2 + (p1[1] - p2[1]) ** 2)

    def _get_paper_size(self, ordered):
        tl, tr, br, bl = ordered
        avg_w = (self._point_distance(tl, tr) + self._point_distance(bl, br)) / 2
        avg_h = (self._point_distance(tl, bl) + self._point_distance(tr, br)) / 2
        if avg_w > avg_h:
            return PAPER_HEIGHT_CM, PAPER_WIDTH_CM
        return PAPER_WIDTH_CM, PAPER_HEIGHT_CM

    def _get_perspective_matrix(self, ordered, paper_w, paper_h):
        src = np.array(
            [
                [0, 0],
                [paper_w, 0],
                [paper_w, paper_h],
                [0, paper_h],
            ],
            dtype=np.float32,
        )
        return cv2.getPerspectiveTransform(src, ordered)

    def _map_paper_point_to_image(self, matrix, paper_x, paper_y):
        point = np.array([[[paper_x, paper_y]]], dtype=np.float32)
        mapped = cv2.perspectiveTransform(point, matrix)[0][0]
        return int(mapped[0]), int(mapped[1])

    def _draw_quad(self, img, ordered):
        for i in range(4):
            x1, y1 = int(ordered[i][0]), int(ordered[i][1])
            x2, y2 = int(ordered[(i + 1) % 4][0]), int(ordered[(i + 1) % 4][1])
            img.draw_line(x1, y1, x2, y2, image.COLOR_GREEN, thickness=2)
        for point in ordered:
            img.draw_cross(int(point[0]), int(point[1]), color=image.COLOR_GREEN, size=5, thickness=2)

    def _draw_projected_circle(self, img, matrix, paper_w, paper_h):
        last_point = None
        for angle in range(0, 361, PROJECTED_CIRCLE_STEP_DEG):
            rad_angle = math.radians(angle)
            paper_x = paper_w / 2 + CIRCLE_RADIUS_CM * math.cos(rad_angle)
            paper_y = paper_h / 2 + CIRCLE_RADIUS_CM * math.sin(rad_angle)
            point = self._map_paper_point_to_image(matrix, paper_x, paper_y)
            if last_point:
                img.draw_line(last_point[0], last_point[1], point[0], point[1], image.COLOR_YELLOW, thickness=2)
            last_point = point

    # --- 追踪主函数 ---
    def run_yolo_tracking(self):
        print("\nStarting YOLO Tracking Mode...")

        while not app.need_exit():
            img = self.cam.read()
            objs = self.detector.detect(img, conf_th=YOLO_CONF_THRESHOLD, iou_th=YOLO_IOU_THRESHOLD, sort=1)
            target = self._select_best_yolo_object(objs)

            if target:
                roi = self._expanded_roi(target)
                img_cv = image.image2cv(img, False, False)
                ordered = self._find_quad_in_roi(img_cv, roi)

                img.draw_rect(target.x, target.y, target.w, target.h, image.COLOR_RED, thickness=2)
                img.draw_rect(roi[0], roi[1], roi[2], roi[3], image.COLOR_BLUE, thickness=1)

                if ordered is not None:
                    paper_w, paper_h = self._get_paper_size(ordered)
                    matrix = self._get_perspective_matrix(ordered, paper_w, paper_h)
                    center_x, center_y = self._map_paper_point_to_image(matrix, paper_w / 2, paper_h / 2)

                    self._draw_quad(img, ordered)
                    self._draw_projected_circle(img, matrix, paper_w, paper_h)
                    img.draw_cross(center_x, center_y, color=image.COLOR_YELLOW, size=8, thickness=2)

                    current_time = time.ticks_ms()
                    if current_time - self.last_point_send_time > self.point_send_interval:
                        self.last_point_send_time = current_time

                        rad_angle = math.radians(self.circle_point_angle)
                        paper_x = paper_w / 2 + CIRCLE_RADIUS_CM * math.cos(rad_angle)
                        paper_y = paper_h / 2 + CIRCLE_RADIUS_CM * math.sin(rad_angle)
                        point_x, point_y = self._map_paper_point_to_image(matrix, paper_x, paper_y)

                        self.current_point_x = point_x
                        self.current_point_y = point_y

                        if UART_SEND_EN:
                            self.send_tracking_point(point_x, point_y, True)

                        self.circle_point_angle = (self.circle_point_angle + self.angle_increment) % 360
                else:
                    center_x = target.x + target.w // 2
                    center_y = target.y + target.h // 2

                    # 找不到四角时，退回普通 YOLO 水平框估算
                    if target.w > target.h: # 横向放置
                        radius_from_w = target.w * (CIRCLE_RADIUS_CM / PAPER_HEIGHT_CM)
                        radius_from_h = target.h * (CIRCLE_RADIUS_CM / PAPER_WIDTH_CM)
                    else: # 纵向放置
                        radius_from_w = target.w * (CIRCLE_RADIUS_CM / PAPER_WIDTH_CM)
                        radius_from_h = target.h * (CIRCLE_RADIUS_CM / PAPER_HEIGHT_CM)

                    pixel_radius = (radius_from_w + radius_from_h) / 2
                    img.draw_circle(center_x, center_y, int(pixel_radius), color=image.COLOR_YELLOW, thickness=2)

                    current_time = time.ticks_ms()
                    if current_time - self.last_point_send_time > self.point_send_interval:
                        self.last_point_send_time = current_time

                        rad_angle = math.radians(self.circle_point_angle)
                        point_x = center_x + int(pixel_radius * math.cos(rad_angle))
                        point_y = center_y + int(pixel_radius * math.sin(rad_angle))

                        self.current_point_x = point_x
                        self.current_point_y = point_y

                        if UART_SEND_EN:
                            self.send_tracking_point(point_x, point_y, True)

                        self.circle_point_angle = (self.circle_point_angle + self.angle_increment) % 360

                label = self.detector.labels[target.class_id]
                img.draw_string(target.x, target.y, f"{label}: {target.score:.2f}", image.COLOR_RED)
                img.draw_cross(self.current_point_x, self.current_point_y, color=image.COLOR_BLUE, size=5, thickness=2)
            else:
                if UART_SEND_EN:
                    self.send_tracking(0, 0, False)

            self.disp.show(img)

# ------------------ 程序入口 ------------------
if __name__ == "__main__":
    tracker = VisionTracker()

    # 使用 YOLO 模型进入追踪模式
    tracker.run_yolo_tracking()
