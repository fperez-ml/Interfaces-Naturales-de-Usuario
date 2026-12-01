import base64
import time
from pathlib import Path
import cv2
import mediapipe as mp
import numpy as np
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles

app = FastAPI()

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"

mp_hands = mp.solutions.hands
mp_draw = mp.solutions.drawing_utils


def classify_gesture(landmarks) -> str | None:
    # Tip landmarks: Index(8), Middle(12), Ring(16), Pinky(20)
    # PIP joint landmarks: Index(6), Middle(10), Ring(14), Pinky(18)
    fingers_up = [
        landmarks[8].y < landmarks[6].y,
        landmarks[12].y < landmarks[10].y,
        landmarks[16].y < landmarks[14].y,
        landmarks[20].y < landmarks[18].y,
    ]
    if all(fingers_up):
        return "Open Palm"
    if fingers_up[0] and fingers_up[1] and not fingers_up[2] and not fingers_up[3]:
        return "Peace Sign"
    if not any(fingers_up):
        return "Closed Fist"
    return None


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    hands = mp_hands.Hands(min_detection_confidence=0.7, max_num_hands=1)

    last_gesture = None
    consecutive_frames = 0
    last_trigger_time = 0.0

    try:
        while True:
            data = await websocket.receive_json()
            msg_type = data.get("type")

            if msg_type == "frame":
                # Decode base64 JPEG from browser
                encoded = data["image"].split(",", 1)[1]
                img_bytes = base64.b64decode(encoded)
                np_arr = np.frombuffer(img_bytes, np.uint8)
                frame = cv2.imdecode(np_arr, cv2.IMREAD_COLOR)
                if frame is None:
                    continue

                # Mirror frame and run MediaPipe
                frame = cv2.flip(frame, 1)
                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                results = hands.process(rgb)

                detected_gesture = None
                triggered = False
                reply = ""

                if results.multi_hand_landmarks:
                    hand_landmarks = results.multi_hand_landmarks[0]
                    mp_draw.draw_landmarks(frame, hand_landmarks, mp_hands.HAND_CONNECTIONS)
                    detected_gesture = classify_gesture(hand_landmarks.landmark)

                # Debounce: require 8 consecutive frames and a 2.5s cooldown
                if detected_gesture and detected_gesture == last_gesture:
                    consecutive_frames += 1
                    if consecutive_frames == 8 and (time.time() - last_trigger_time) > 2.5:
                        last_trigger_time = time.time()
                        triggered = True
                        reply = f"Gesture detected: {detected_gesture}"
                else:
                    last_gesture = detected_gesture
                    consecutive_frames = 1 if detected_gesture else 0

                # Encode annotated frame back to browser
                _, buffer = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 75])
                annotated_b64 = base64.b64encode(buffer).decode("utf-8")

                await websocket.send_json({
                    "type": "vision",
                    "image": f"data:image/jpeg;base64,{annotated_b64}",
                    "gesture": detected_gesture or "None",
                    "triggered": triggered,
                    "reply": reply,
                })

            elif msg_type == "voice":
                transcript = data.get("transcript", "").strip()
                cmd = transcript.lower()
                if "hello" in cmd or "hi" in cmd:
                    reply = "Hello! Voice and gesture controls are active."
                elif "status" in cmd:
                    reply = "Container backend is online and tracking."
                else:
                    reply = f"Voice command received: {transcript}"

                await websocket.send_json({
                    "type": "action",
                    "source": "Voice",
                    "command": transcript,
                    "reply": reply,
                })

    except WebSocketDisconnect:
        pass
    finally:
        hands.close()


# Must be registered AFTER /ws so WebSocket connections are not intercepted
app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")