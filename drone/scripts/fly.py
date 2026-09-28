"""Keyboard control for the Tello.

T          takeoff
L          land
W / S      forward / back
A / D      left / right
Up / Down  up / down
Left / Right  rotate left / right
Esc        land and quit
Backspace  EMERGENCY: cut motors (drone drops)
"""
from djitellopy import Tello
import pygame

SPEED = 50  # 0-100
FPS = 20

tello = Tello()
tello.connect()
print("Battery:", tello.get_battery())

tello.streamon()
reader = tello.get_frame_read()

pygame.init()
screen = pygame.display.set_mode((960, 720))
pygame.display.set_caption("Tello - T takeoff, L land, Esc quit")
font = pygame.font.SysFont(None, 32)
clock = pygame.time.Clock()

flying = False

try:
    running = True
    while running:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    running = False
                elif event.key == pygame.K_t and not flying:
                    tello.takeoff()
                    flying = True
                elif event.key == pygame.K_l and flying:
                    tello.land()
                    flying = False
                elif event.key == pygame.K_BACKSPACE:
                    tello.emergency()
                    flying = False

        # held keys -> velocities
        keys = pygame.key.get_pressed()
        left_right = (keys[pygame.K_d] - keys[pygame.K_a]) * SPEED
        forward_back = (keys[pygame.K_w] - keys[pygame.K_s]) * SPEED
        up_down = (keys[pygame.K_UP] - keys[pygame.K_DOWN]) * SPEED
        yaw = (keys[pygame.K_RIGHT] - keys[pygame.K_LEFT]) * SPEED

        # sending every frame also keeps the Tello from auto-landing
        if flying:
            tello.send_rc_control(left_right, forward_back, up_down, yaw)

        frame = reader.frame
        if frame is not None:
            h, w = frame.shape[:2]
            surface = pygame.image.frombuffer(frame.tobytes(), (w, h), "RGB")
            screen.blit(pygame.transform.scale(surface, screen.get_size()), (0, 0))

        status = f"Battery: {tello.get_battery()}%   {'FLYING' if flying else 'LANDED'}"
        screen.blit(font.render(status, True, (255, 255, 0)), (10, 10))
        pygame.display.flip()
        clock.tick(FPS)
finally:
    if flying:
        tello.land()
    tello.streamoff()
    pygame.quit()
