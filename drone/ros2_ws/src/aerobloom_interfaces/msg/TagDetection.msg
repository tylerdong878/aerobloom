# One AprilTag seen in a camera image (tag_detector).
int32 id
geometry_msgs/Pose pose   # tag in the camera's optical frame (x right, y down, z forward);
                          # the tag's z axis points out of its face
float32 center_x          # tag centre in the image, -1 (left edge) .. 1 (right edge)
float32 center_y          # -1 (top) .. 1 (bottom)
float32 size_px           # mean side length in pixels
