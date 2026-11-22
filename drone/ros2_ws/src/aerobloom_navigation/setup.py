from setuptools import find_packages, setup

package_name = 'aerobloom_navigation'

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
    maintainer='Tyler Dong',
    maintainer_email='dong.ty@northeastern.edu',
    description='3D navigation on the VSLAM map.',
    license='Apache-2.0',
    tests_require=['pytest'],
    entry_points={
        'console_scripts': [
            'navigator = aerobloom_navigation.navigator:main',
            'inspector = aerobloom_navigation.inspector:main',
            'waypoint = aerobloom_navigation.waypoint:main',
            'dry_run = aerobloom_navigation.dry_run:main',
            'map_publisher = aerobloom_navigation.dry_run:map_publisher',
            'drone_marker = aerobloom_navigation.drone_marker:main',
            'localizer = aerobloom_navigation.localizer:main',
            'tag = aerobloom_navigation.tag:main',
        ],
    },
)
