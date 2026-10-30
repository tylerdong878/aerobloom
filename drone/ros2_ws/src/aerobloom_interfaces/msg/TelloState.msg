# Raw Tello state packet, fields and units exactly as the drone sends them.
# Several are only valid while flying: with the motors off vgx/vgy read 0 and tof 10.
std_msgs/Header header

int32 pitch    # deg
int32 roll     # deg
int32 yaw      # deg, clockwise positive, zero at power-on
int32 vgx      # speed, dm/s
int32 vgy
int32 vgz
float32 agx    # acceleration, mg
float32 agy
float32 agz
int32 h        # height above takeoff, cm
int32 tof      # downward time-of-flight distance, cm
float32 baro   # barometer, m
int32 bat      # %
int32 templ    # deg C
int32 temph
int32 time     # motor-on time, s
