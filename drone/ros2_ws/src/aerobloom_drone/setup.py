from setuptools import find_packages, setup

package_name = 'aerobloom_drone'

setup(
    name=package_name,
    version='0.1.0',
    packages=find_packages(exclude=['test']),
    data_files=[
        ('share/ament_index/resource_index/packages',
            ['resource/' + package_name]),
        ('share/' + package_name, ['package.xml']),
    ],
    install_requires=['setuptools'],
    zip_safe=True,
    maintainer='João Luiz Godoy',
    maintainer_email='jluiztgp@gmail.com',
    description='Nodes that talk to the Tello.',
    license='Apache-2.0',
    tests_require=['pytest'],
    entry_points={
        'console_scripts': [
            'camera_feed_publisher = aerobloom_drone.camera_feed_publisher:main',
            'keyboard_teleop = aerobloom_drone.keyboard_teleop:main',
            'tello_odometry = aerobloom_drone.tello_odometry:main',
            'video_recorder = aerobloom_drone.video_recorder:main',
        ],
    },
)
