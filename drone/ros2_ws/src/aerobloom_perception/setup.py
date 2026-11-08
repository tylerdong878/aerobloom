from setuptools import find_packages, setup

package_name = 'aerobloom_perception'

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
    description='Off-board perception on the Tello camera stream.',
    license='Apache-2.0',
    tests_require=['pytest'],
    entry_points={
        'console_scripts': [
            'depth_estimator = aerobloom_perception.depth_estimator:main',
            'export_map = aerobloom_perception.export_map:main',
            'tag_detector = aerobloom_perception.tag_detector:main',
        ],
    },
)
