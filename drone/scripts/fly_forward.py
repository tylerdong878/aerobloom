from djitellopy import Tello
import cv2

tello = Tello()
tello.connect()

tello.streamon()
reader = tello.get_frame_read()

while True:
    frame = reader.frame
    frame = cv2.cvtColor(frame, cv2.COLOR_RGB2BGR)
    cv2.imshow("Tello", frame)
    if cv2.waitKey(1) & 0xFF == ord("q"):
        break

tello.streamoff()
cv2.destroyAllWindows()