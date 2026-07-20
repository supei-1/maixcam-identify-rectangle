# 导入必要的模块
from maix import image, camera, display, app, time, uart, touchscreen
import math
import json # 导入 json 模块用于文件操作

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

        data_packet = bytearray([0xaa, 0, outx & 0xFF, outy & 0xFF, pw, ph, 0, 0, 0, 0xbb])
        # print(f"Sending: X_dev={outx}, Y_dev={outy}, PW={pw}, PH={ph}") # 调试时可取消注释
        self.uart.write(bytes(data_packet))

    # --- 追踪主函数 ---
    def run_ported_tracking(self, thr_black, thr_write):
        print("\nStarting Ported Tracking Mode...")
        target_offset = [0, 0] # 目标中心偏移量

        while not app.need_exit():
            img = self.cam.read()

            black_blobs = img.find_blobs([thr_black], merge=False)

            if black_blobs:
                black_blobs.sort(key=lambda b: b.area(), reverse=True)

                for single_black_blob in black_blobs:
                    if single_black_blob.w() == 0 or single_black_blob.h() == 0: continue
                    density = single_black_blob.pixels() / (single_black_blob.w() * single_black_blob.h())

                    if density < 0.4:
                        write_blobs = img.find_blobs([thr_write], pixels_threshold=1000, roi=single_black_blob.rect(), merge=False)

                        if write_blobs:
                            largest_white = max(write_blobs, key=lambda b: b.area())

                            area_ratio = largest_white.pixels() / single_black_blob.pixels() if single_black_blob.pixels() > 0 else 0
                            is_area_ratio_ok = 1.5 < area_ratio < 8.0

                            center_dist_x = abs(largest_white.cx() - single_black_blob.cx())
                            center_dist_y = abs(largest_white.cy() - single_black_blob.cy())
                            is_center_close = center_dist_x < 15 and center_dist_y < 15

                            if is_area_ratio_ok and is_center_close:
                                # --- 目标已确认，开始处理圆形轨迹 ---

                                # 计算虚拟圆的像素半径
                                center_x = largest_white.cx()
                                center_y = largest_white.cy()

                                # 纸张实际尺寸与虚拟圆半径 (cm)
                                PAPER_WIDTH_CM = 17.4
                                PAPER_HEIGHT_CM = 26.0
                                CIRCLE_RADIUS_CM = 6.0

                                pixel_w = largest_white.w()
                                pixel_h = largest_white.h()

                                # 判断纸张是横向还是纵向放置，以正确应用比例
                                if pixel_w > pixel_h: # 横向放置
                                    radius_from_w = pixel_w * (CIRCLE_RADIUS_CM / PAPER_HEIGHT_CM)
                                    radius_from_h = pixel_h * (CIRCLE_RADIUS_CM / PAPER_WIDTH_CM)
                                else: # 纵向放置
                                    radius_from_w = pixel_w * (CIRCLE_RADIUS_CM / PAPER_WIDTH_CM)
                                    radius_from_h = pixel_h * (CIRCLE_RADIUS_CM / PAPER_HEIGHT_CM)

                                # 取平均值以增加在倾斜视角下的稳定性
                                pixel_radius = (radius_from_w + radius_from_h) / 2

                                # 在图像上绘制虚拟圆
                                img.draw_circle(center_x, center_y, int(pixel_radius), color=image.COLOR_YELLOW, thickness=2)

                                # 按时间间隔，更新点的位置并发送数据
                                current_time = time.ticks_ms()
                                if current_time - self.last_point_send_time > self.point_send_interval:
                                    self.last_point_send_time = current_time

                                    # 计算当前角度在圆周上的点的坐标 (顺时针)
                                    rad_angle = math.radians(self.circle_point_angle)
                                    point_x = center_x + int(pixel_radius * math.cos(rad_angle))
                                    point_y = center_y + int(pixel_radius * math.sin(rad_angle))

                                    # 更新当前点的位置，用于持续绘制
                                    self.current_point_x = point_x
                                    self.current_point_y = point_y

                                    # 发送该点的数据
                                    self.sending_data(point_x, point_y, largest_white.w() // 2, largest_white.h() // 2)

                                    # 更新角度，为下一个点做准备
                                    self.circle_point_angle = (self.circle_point_angle + self.angle_increment) % 360

                                # 在每一帧都绘制当前点
                                img.draw_cross(self.current_point_x, self.current_point_y, color=image.COLOR_BLUE, size=5, thickness=2)

                                # 找到有效目标后，跳出对当前帧其他黑色色块的检查
                                break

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
