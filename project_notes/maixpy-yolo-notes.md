# MaixPy YOLO notes for rectangle-target tracking

Official sources reviewed:

- https://wiki.sipeed.com/maixpy/doc/zh/vision/yolov5.html
- https://wiki.sipeed.com/maixpy/api/maix/nn.html
- https://wiki.sipeed.com/maixpy/doc/zh/vision/maixhub_train.html
- https://wiki.sipeed.com/maixpy/doc/zh/ai_model_converter/maixcam.html

Important points:

- MaixPy supports YOLOv5, YOLOv8, YOLO11, and YOLO26 through `maix.nn`.
- Basic use:
  - `from maix import camera, display, image, nn, app`
  - `detector = nn.YOLOv5(model="/root/models/model.mud", dual_buff=True)`
  - `cam = camera.Camera(detector.input_width(), detector.input_height(), detector.input_format())`
  - `objs = detector.detect(img, conf_th=0.5, iou_th=0.45, sort=1)`
- Detection results provide a horizontal bounding box: `obj.x`, `obj.y`, `obj.w`, `obj.h`, plus `obj.class_id` and `obj.score`.
- A normal object-detection YOLO model does not output tilted rectangle corners. For true four-corner tracking, use one of:
  - train a pose/keypoint model with four corner points
  - train YOLO to detect the target, then run local corner detection inside the detected ROI
  - train a segmentation model if available in the target runtime/workflow
- The model path points to a `.mud` file on the MaixCAM device. The `.mud` describes the actual `.cvimodel`, input type, scale/mean, model type, and labels.
- Official pretrained COCO YOLO models do not have a generic custom "rectangle target" class. A custom target requires training/deploying a custom object detection model through MaixHub or offline training/conversion.
- For the current prototype, `YOLO_MODEL_PATH = "/root/models/rectangle_yolov5.mud"` must be changed to the actual deployed model path.

## User model: 矩形识别model

- Local model folder: `D:\yxf\maicam\test\models\矩形识别model`.
- MaixCAM model files are present:
  - `model_293441.mud`
  - `model_293441.cvimodel`
- The `.mud` file says:
  - `model_type = yolov5`
  - `input_type = rgb`
  - label: `矩形`
  - model file: `model_293441.cvimodel`
- MaixHub generated example uses:
  - local path: `model_293441.mud`
  - device path fallback: `/root/models/maixhub/293441/model_293441.mud`
  - `detector = nn.YOLOv5(model=model_path)`
  - `camera.Camera(detector.input_width(), detector.input_height(), detector.input_format())`
- Report says input size is `224 x 224 x 3`.
- Report best validation accuracy is about `0.545`, so this is usable for testing but may not be very stable.

## New MaixHub training: 293459

- User screenshot shows:
  - training ID: `293459`
  - platform: `maixcam`
  - accuracy: `0.909`
- Current code now tries these model paths first:
  - `/root/models/maixhub/293459/model_293459.mud`
  - `/root/models/model_293459.mud`
  - `model_293459.mud`
- Label is still assumed to be `矩形`.
