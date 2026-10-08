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
import os
if os.environ.get("TELLO_SIM"):
    from sim import SimTello as Tello  # fake drone, see sim/ at repo root
else:
    from djitellopy import Tello
import logging
import pygame

SPEED = 50  # 0-100
FPS = 20

# djitellopy logs every rc command (20/s); we print our own when it changes
Tello.LOGGER.setLevel(logging.WARNING)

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
held = set()  # tracked from KEYDOWN/KEYUP; key.get_pressed() doesn't register in the box
last_rc = None

try:
    running = True
    while running:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            elif event.type == pygame.WINDOWFOCUSLOST:
                held.clear()  # otherwise a key held while alt-tabbing stays "held"
            elif event.type == pygame.KEYUP:
                held.discard(event.key)
            elif event.type == pygame.KEYDOWN:
                held.add(event.key)
                if event.key == pygame.K_ESCAPE:
                    running = False
                elif event.key == pygame.K_t and not flying:
                    # the 'ok' reply to takeoff often gets lost while streaming,
                    # even though the drone took off, so treat it as flying anyway
                    try:
                        tello.takeoff()
                    except Exception as e:
                        print("takeoff reply error (assuming airborne):", e)
                    flying = True
                elif event.key == pygame.K_l and flying:
                    try:
                        tello.land()
                    except Exception as e:
                        print("land reply error:", e)
                    flying = False
                elif event.key == pygame.K_BACKSPACE:
                    tello.emergency()
                    flying = False

        # held keys -> velocities
        def axis(pos, neg):
            return ((pos in held) - (neg in held)) * SPEED
        left_right = axis(pygame.K_d, pygame.K_a)
        forward_back = axis(pygame.K_w, pygame.K_s)
        up_down = axis(pygame.K_UP, pygame.K_DOWN)
        yaw = axis(pygame.K_RIGHT, pygame.K_LEFT)

        # sending every frame also keeps the Tello from auto-landing
        if flying:
            rc = (left_right, forward_back, up_down, yaw)
            if rc != last_rc:
                print("rc", *rc)
                last_rc = rc
            tello.send_rc_control(*rc)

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
        try:
            tello.land()
        except Exception as e:
            print("land reply error:", e)
    tello.streamoff()
    pygame.quit()
