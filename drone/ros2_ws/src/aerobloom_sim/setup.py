from glob import glob

from setuptools import find_packages, setup

package_name = 'aerobloom_sim'

setup(
    name=package_name,
    version='0.1.0',
    packages=find_packages(exclude=['test']),
    data_files=[
        ('share/ament_index/resource_index/packages',
            ['resource/' + package_name]),
        ('share/' + package_name, ['package.xml']),
        ('share/' + package_name + '/launch', glob('launch/*.launch.py')),
        ('share/' + package_name + '/config', glob('config/*.yaml')),
        ('share/' + package_name + '/rviz', glob('rviz/*.rviz')),
    ],
    install_requires=['setuptools'],
    zip_safe=True,
    maintainer='Tyler Dong',
    maintainer_email='dong.ty@northeastern.edu',
    description='The drone stack on the simulator.',
    license='Apache-2.0',
    tests_require=['pytest'],
    entry_points={
        'console_scripts': [
            'sim_drone = aerobloom_sim.sim_drone:main',
            'vslam_check = aerobloom_sim.vslam_check:main',
            'sim_window = aerobloom_sim.sim_window:main',
            'garden = aerobloom_sim.garden:main',
        ],
    },
)
