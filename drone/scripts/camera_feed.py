import os
if os.environ.get("TELLO_SIM"):
    from sim import SimTello as Tello  # fake drone, see sim/ at repo root
else:
    from djitellopy import Tello
import pygame

# pygame instead of cv2.imshow: cv2's window hangs on Fedora once PyAV is decoding

tello = Tello()
tello.connect()

tello.streamon()
reader = tello.get_frame_read()

pygame.init()
screen = pygame.display.set_mode((960, 720))
pygame.display.set_caption("Tello - q to quit")
clock = pygame.time.Clock()

running = True
while running:
    for event in pygame.event.get():
        if event.type == pygame.QUIT or (event.type == pygame.KEYDOWN and event.key == pygame.K_q):
            running = False

    frame = reader.frame
    h, w = frame.shape[:2]
    surface = pygame.image.frombuffer(frame.tobytes(), (w, h), "RGB")
    screen.blit(pygame.transform.scale(surface, screen.get_size()), (0, 0))
    pygame.display.flip()
    clock.tick(30)

tello.streamoff()
pygame.quit()
