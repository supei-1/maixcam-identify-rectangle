# 导入必要的模块
from maix import image, camera, display, app, time, uart, touchscreen
import math
import json # 导入 json 模块用于文件操作
import cv2
import numpy as np

# ------------------ 配置与常量定义 ------------------

# 屏幕与摄像头参数
SCREEN_WIDTH, SCREEN_HEIGHT = 320, 240
CAMERA_RESOLUTION = (SCREEN_WIDTH, SCREEN_HEIGHT)

# 串口通信常量
UART_DEVICE = "/dev/ttyS0" # 根据实际连接的串口修改
UART_BAUDRATE = 115200

# ------------------ 配置文件路径 ------------------
CONFIG_FILE = "/root/tracker_config.json"

# LAB 参数范围常量
PARAM_RANGES = {
    "L_min": (0, 100), "L_max": (0, 100),
    "A_min": (-128, 127), "A_max": (-128, 127),
    "B_min": (-128, 127), "B_max": (-128, 127)
}

# 其他常量
ADJUST_STEP = 2
TOUCH_DEBOUNCE_MS = 180
BUTTON_MARGIN_X = 4
BUTTON_MARGIN_Y = 4
MIN_RECT_AREA = 2000
MIN_RECT_ASPECT = 0.45
MAX_RECT_ASPECT = 2.8
APPROX_EPSILON_RATIO = 0.02
ADAPTIVE_BLOCK_SIZE = 31
ADAPTIVE_C = 8
DETECT_EVERY_N_FRAMES = 1
MAX_TARGET_MISS_FRAMES = 3
PROJECTED_CIRCLE_STEP_DEG = 30

# 纸张实际尺寸与虚拟圆半径 (cm)
PAPER_WIDTH_CM = 17.4
PAPER_HEIGHT_CM = 26.0
CIRCLE_RADIUS_CM = 6.0

# ------------------ 核心类定义 ------------------

class VisionTracker:
    def __init__(self):
        # 硬件初始化
        self.cam = camera.Camera(*CAMERA_RESOLUTION)
        self.disp = display.Display()
        self.ts = touchscreen.TouchScreen()
        self.uart = uart.UART(UART_DEVICE, UART_BAUDRATE)

        # 阈值参数 (默认值)
        self.thresholds = {
            "black": {"L_min": 0, "L_max": 42, "A_min": -20, "A_max": 20, "B_min": -20, "B_max": 20},
            "white": {"L_min": 55, "L_max": 100, "A_min": -20, "A_max": 20, "B_min": -20, "B_max": 20}
        }

        # --- 启动时加载LAB阈值配置 ---
        self._load_config()

        # UI 状态变量
        self.editing_target = "black" # 当前调节的目标: "black" 或 "white"
        self.in_binary_mode = False
        self.exit_flag = False
        self.selected_param = None
        self.touch_was_pressed = False
        self.last_param_adjust_time = 0
        self.ui_img = image.Image(SCREEN_WIDTH, SCREEN_HEIGHT)
        self.buttons = {"exit": None, "binary": None, "target": None, "params": {}}
        self._init_ui()

        # --- 圆形轨迹相关参数 ---
        self.circle_point_angle = 0      # 圆上点的当前角度(0-360)
        self.angle_increment = 1         # 每次发送点后角度增加量 (360度 / 360个点 = 1度/点)
        self.point_send_interval = 42    # 发送点的时间间隔(ms)。(15.12秒 * 1000ms/s) / 360个点 ≈ 42ms/点
        self.last_point_send_time = 0    # 上次发送点的时间戳
        
        # --- 用于存储当前点的位置 ---
        self.current_point_x = SCREEN_WIDTH // 2
        self.current_point_y = SCREEN_HEIGHT // 2

        # --- 目标检测缓存，用于降低每帧 OpenCV 运算量 ---
        self.frame_count = 0
        self.cached_target = None
        self.target_miss_frames = 0


    # --- 加载和保存配置 ---
    def _load_config(self):
        try:
            with open(CONFIG_FILE, "r") as f:
                config_data = json.load(f)
                # 验证加载的数据是否完整
                if "black" in config_data and "white" in config_data:
                    self.thresholds = config_data
                    print(f"Successfully loaded thresholds from {CONFIG_FILE}")
                else:
                    print("Config file is incomplete. Using default thresholds.")
        except (OSError, ValueError):
            print(f"Config file not found or invalid. Using default thresholds.")
            pass # 文件不存在或格式错误，则使用默认值

    def _save_config(self):
        try:
            with open(CONFIG_FILE, "w") as f:
                json.dump(self.thresholds, f)
                print(f"Successfully saved thresholds to {CONFIG_FILE}")
        except OSError as e:
            print(f"Error: Could not save config file. {e}")

    # --- UI 辅助函数 ---
    def _init_ui(self):
        self.ui_img.draw_rect(0, 0, self.ui_img.width(), self.ui_img.height(), image.COLOR_WHITE)
        self.buttons["exit"] = self._draw_button("< Exit", x=SCREEN_WIDTH - self._get_button_width("< Exit"), y=0)
        self.buttons["binary"] = self._draw_button("< Binary", x=(SCREEN_WIDTH - self._get_button_width("< Binary")) // 2, y=0)
        self.buttons["target"] = self._draw_button("< Target", x=SCREEN_WIDTH - self._get_button_width("< Target") - self._get_button_width("< Exit"), y=0)

        param_labels = ["<L_min", "<L_max", "<A_min", "<A_max", "<B_min", "<B_max"]
        y_offset = 0
        for label in param_labels:
            self.buttons["params"][label] = self._draw_button(label, x=0, y=y_offset)
            y_offset += self.buttons["params"][label][3]

    def _get_text_size(self, text): return image.string_size(text)
    def _get_button_width(self, text): return 2 * BUTTON_MARGIN_X + self._get_text_size(text)[0]
    def _get_button_height(self, text): return 2 * BUTTON_MARGIN_Y + self._get_text_size(text)[1]
    def _draw_button(self, text, x, y):
        w, h = self._get_button_width(text), self._get_button_height(text)
        self.ui_img.draw_rect(x, y, w, h, image.COLOR_WHITE, 2)
        self.ui_img.draw_string(x + BUTTON_MARGIN_X, y + BUTTON_MARGIN_Y, text, image.COLOR_WHITE)
        return [x, y, w, h]
    def _is_touch_in_button(self, x, y, btn_pos): return (btn_pos[0] < x < btn_pos[0] + btn_pos[2]) and (btn_pos[1] < y < btn_pos[1] + btn_pos[3])

    def _update_ui_status(self, img):
        status_y = sum(btn[3] for btn in self.buttons["params"].values()) + 10
        img.draw_rect(0, status_y, SCREEN_WIDTH, SCREEN_HEIGHT - status_y, image.COLOR_WHITE)

        target_text = f"Editing: {self.editing_target.upper()}"
        img.draw_string(SCREEN_WIDTH - 150, status_y + 20, target_text, image.COLOR_BLUE)

        current_params = self.thresholds[self.editing_target]
        for i, (param, value) in enumerate(current_params.items()):
            color = image.COLOR_RED if param == self.selected_param else image.COLOR_BLACK
            img.draw_string(10, status_y + i * 15, f"{param}: {value}", color)
        mode_text = "Binary: ON" if self.in_binary_mode else "Binary: OFF"
        img.draw_string(SCREEN_WIDTH - 150, status_y, mode_text, image.COLOR_BLACK)

    def _handle_touch(self, x, y, is_new_press, current_time):
        if self._is_touch_in_button(x, y, self.buttons["exit"]):
            if is_new_press: self.exit_flag = True
        elif self._is_touch_in_button(x, y, self.buttons["binary"]):
            if is_new_press: self.in_binary_mode = not self.in_binary_mode
        elif self._is_touch_in_button(x, y, self.buttons["target"]):
            if is_new_press:
                self.editing_target = "white" if self.editing_target == "black" else "black"
        else:
            for label, btn_pos in self.buttons["params"].items():
                if self._is_touch_in_button(x, y, btn_pos):
                    if is_new_press: self.selected_param = label[1:]
                    return
            if x > SCREEN_WIDTH / 2 and self.selected_param:
                if is_new_press or current_time - self.last_param_adjust_time >= TOUCH_DEBOUNCE_MS:
                    self._adjust_param(y)
                    self.last_param_adjust_time = current_time

    def _adjust_param(self, touch_y):
        param = self.selected_param
        if param is None:
            return
        param_range = PARAM_RANGES.get(param)
        if param_range is None:
            return
        min_val, max_val = param_range
        current_params = self.thresholds[self.editing_target]
        current_value = current_params.get(param)
        if current_value is None:
            return
        if touch_y < SCREEN_HEIGHT / 2: new_val = current_value + ADJUST_STEP
        else: new_val = current_value - ADJUST_STEP
        current_params[param] = max(min_val, min(new_val, max_val))

    # --- 阈值调节主函数 ---
    def run_threshold_adjust(self):
        print("Starting Threshold Adjustment UI...")
        self.exit_flag = False # 重置退出标志
        while not self.exit_flag:
            img = self.cam.read()
            original_img = img.copy()
            img.draw_image(0, 0, self.ui_img)

            current_params = self.thresholds[self.editing_target]
            current_threshold_tuple = tuple(current_params.values())

            if self.in_binary_mode:
                max_btn_width = max(btn[2] for btn in self.buttons["params"].values())
                top_btn_height = self.buttons["exit"][3]
                binary_area = {
                    "x": max_btn_width + 5, "y": top_btn_height + 5,
                    "w": SCREEN_WIDTH - max_btn_width - 10, "h": SCREEN_HEIGHT - top_btn_height - 130
                }
                crop = original_img.crop(binary_area["x"], binary_area["y"], binary_area["w"], binary_area["h"])
                crop.binary([current_threshold_tuple])
                img.draw_image(binary_area["x"], binary_area["y"], crop)
                img.draw_rect(binary_area["x"], binary_area["y"], binary_area["w"], binary_area["h"], image.COLOR_RED, 1)

            touch_x, touch_y, pressed = self.ts.read()
            if pressed:
                adj_x, adj_y = image.resize_map_pos_reverse(SCREEN_WIDTH, SCREEN_HEIGHT, self.disp.width(), self.disp.height(), image.Fit.FIT_CONTAIN, touch_x, touch_y)
                current_time = time.ticks_ms()
                is_new_press = not self.touch_was_pressed
                self._handle_touch(adj_x, adj_y, is_new_press, current_time)
                self.touch_was_pressed = True
            else:
                self.touch_was_pressed = False

            self._update_ui_status(img)
            self.disp.show(img)

        # --- 退出时保存配置 ---
        self._save_config()

        final_thr_black = tuple(self.thresholds["black"].values())
        final_thr_write = tuple(self.thresholds["white"].values())
        return final_thr_black, final_thr_write

    # --- 数据发送函数 ---
    def sending_data(self, x, y, pw, ph):
        center_x, center_y = SCREEN_WIDTH // 2, SCREEN_HEIGHT // 2
        outx = max(-100, min(100, x - center_x))
        outy = max(-100, min(100, y - center_y))
        pw = max(0, min(255, pw))
        ph = max(0, min(255, ph))

        data_packet = bytearray([0xaa, 0, outx & 0xFF, outy & 0xFF, pw, ph, 0, 0, 0, 0xbb])
        # print(f"Sending: X_dev={outx}, Y_dev={outy}, PW={pw}, PH={ph}") # 调试时可取消注释
        self.uart.write(bytes(data_packet))

    # --- 斜矩形识别辅助函数 ---
    def _find_best_rectangle(self, img_cv):
        gray = cv2.cvtColor(img_cv, cv2.COLOR_RGB2GRAY)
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
        best = None

        for contour in contours:
            area = cv2.contourArea(contour)
            if area < MIN_RECT_AREA:
                continue

            perimeter = cv2.arcLength(contour, True)
            approx = cv2.approxPolyDP(contour, APPROX_EPSILON_RATIO * perimeter, True)
            if len(approx) != 4:
                continue

            x, y, w, h = cv2.boundingRect(approx)
            if h == 0:
                continue

            aspect = w / h
            if aspect < MIN_RECT_ASPECT or aspect > MAX_RECT_ASPECT:
                continue

            if best is None or area > best["area"]:
                best = {"area": area, "rect": (x, y, w, h), "approx": approx}

        return best

    def _order_points(self, points):
        pts = points.reshape(4, 2).astype("float32")
        ordered = np.zeros((4, 2), dtype="float32")

        point_sum = pts.sum(axis=1)
        ordered[0] = pts[np.argmin(point_sum)] # top-left
        ordered[2] = pts[np.argmax(point_sum)] # bottom-right

        point_diff = np.diff(pts, axis=1).reshape(4)
        ordered[1] = pts[np.argmin(point_diff)] # top-right
        ordered[3] = pts[np.argmax(point_diff)] # bottom-left

        return ordered

    def _draw_corner_rect(self, img, ordered, color=image.COLOR_RED):
        for i in range(4):
            x1, y1 = int(ordered[i][0]), int(ordered[i][1])
            x2, y2 = int(ordered[(i + 1) % 4][0]), int(ordered[(i + 1) % 4][1])
            img.draw_line(x1, y1, x2, y2, color, thickness=2)
        for point in ordered:
            x, y = int(point[0]), int(point[1])
            img.draw_cross(x, y, color=image.COLOR_GREEN, size=5, thickness=2)

    def _point_distance(self, p1, p2):
        return math.sqrt((p1[0] - p2[0]) ** 2 + (p1[1] - p2[1]) ** 2)

    def _get_paper_size(self, ordered):
        tl, tr, br, bl = ordered
        top_w = self._point_distance(tl, tr)
        bottom_w = self._point_distance(bl, br)
        left_h = self._point_distance(tl, bl)
        right_h = self._point_distance(tr, br)

        avg_w = (top_w + bottom_w) / 2
        avg_h = (left_h + right_h) / 2
        if avg_w > avg_h:
            return PAPER_HEIGHT_CM, PAPER_WIDTH_CM
        return PAPER_WIDTH_CM, PAPER_HEIGHT_CM

    def _get_perspective_matrix(self, ordered, paper_w, paper_h):
        dst = np.array(
            [
                [0, 0],
                [paper_w, 0],
                [paper_w, paper_h],
                [0, paper_h],
            ],
            dtype="float32",
        )
        return cv2.getPerspectiveTransform(dst, ordered)

    def _map_paper_point_to_image(self, matrix, paper_x, paper_y):
        point = np.array([[[paper_x, paper_y]]], dtype=np.float32)
        mapped = cv2.perspectiveTransform(point, matrix)[0][0]
        return int(mapped[0]), int(mapped[1])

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

    def _find_target_by_rect(self, img, _thr_black, _thr_write):
        img_cv = image.image2cv(img, False, False)
        best = self._find_best_rectangle(img_cv)
        if not best:
            return None

        x, y, w, h = best["rect"]
        if w <= 0 or h <= 0:
            return None

        ordered = self._order_points(best["approx"])
        paper_w, paper_h = self._get_paper_size(ordered)
        matrix = self._get_perspective_matrix(ordered, paper_w, paper_h)
        center_x, center_y = self._map_paper_point_to_image(matrix, paper_w / 2, paper_h / 2)

        return ordered, matrix, (center_x, center_y), (paper_w, paper_h), (w, h)

    # --- 追踪主函数 ---
    def run_ported_tracking(self, thr_black, thr_write):
        print("\nStarting Ported Tracking Mode...")

        while not app.need_exit():
            img = self.cam.read()

            self.frame_count += 1
            should_detect = (
                self.cached_target is None
                or self.frame_count % DETECT_EVERY_N_FRAMES == 0
            )

            if should_detect:
                target = self._find_target_by_rect(img, thr_black, thr_write)
                if target:
                    self.cached_target = target
                    self.target_miss_frames = 0
                else:
                    self.target_miss_frames += 1
                    if self.target_miss_frames >= MAX_TARGET_MISS_FRAMES:
                        self.cached_target = None

            target = self.cached_target

            if target:
                ordered, matrix, paper_center, paper_size, rect_size = target
                self._draw_corner_rect(img, ordered)

                # --- 目标已确认，开始处理圆形轨迹 ---

                center_x, center_y = paper_center
                paper_w, paper_h = paper_size
                self._draw_projected_circle(img, matrix, paper_w, paper_h)
                img.draw_cross(center_x, center_y, color=image.COLOR_YELLOW, size=8, thickness=2)

                # 按时间间隔，更新点的位置并发送数据
                current_time = time.ticks_ms()
                if current_time - self.last_point_send_time > self.point_send_interval:
                    self.last_point_send_time = current_time

                    # 在纸面真实坐标中计算圆周点，再反投影回摄像头图像坐标
                    rad_angle = math.radians(self.circle_point_angle)
                    paper_x = paper_w / 2 + CIRCLE_RADIUS_CM * math.cos(rad_angle)
                    paper_y = paper_h / 2 + CIRCLE_RADIUS_CM * math.sin(rad_angle)
                    point_x, point_y = self._map_paper_point_to_image(matrix, paper_x, paper_y)

                    # 更新当前点的位置，用于持续绘制
                    self.current_point_x = point_x
                    self.current_point_y = point_y

                    # 发送该点的数据
                    rect_w, rect_h = rect_size
                    self.sending_data(point_x, point_y, rect_w // 2, rect_h // 2)

                    # 更新角度，为下一个点做准备
                    self.circle_point_angle = (self.circle_point_angle + self.angle_increment) % 360

                # 在每一帧都绘制当前点
                img.draw_cross(self.current_point_x, self.current_point_y, color=image.COLOR_BLUE, size=5, thickness=2)

            self.disp.show(img)

# ------------------ 程序入口 ------------------
if __name__ == "__main__":
    tracker = VisionTracker()

    # 运行阈值调节界面
    final_thr_black, final_thr_write = tracker.run_threshold_adjust()

    print("\nAdjustment complete!")
    print(f"Final Black Threshold: {final_thr_black}")
    print(f"Final White Threshold: {final_thr_write}")

    # 使用调节好的阈值进入追踪模式
    tracker.run_ported_tracking(final_thr_black, final_thr_write)
