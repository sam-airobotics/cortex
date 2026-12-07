#include <chrono>
#include <cmath>
#include <memory>
#include <vector>

#include "rclcpp/rclcpp.hpp"
#include "sensor_msgs/msg/laser_scan.hpp"

using namespace std::chrono_literals;

class LidarPub : public rclcpp::Node
{
public:
  LidarPub()
  : Node("lidar_pub")
  {
    // Best-effort sensor QoS is standard for LiDAR streams
    publisher_ = this->create_publisher<sensor_msgs::msg::LaserScan>(
      "scan", rclcpp::SensorDataQoS());

    timer_ = this->create_wall_timer(
      100ms, std::bind(&LidarPub::timer_callback, this));
  }

private:
  void timer_callback()
  {
    sensor_msgs::msg::LaserScan scan;
    scan.header.stamp = this->now();
    scan.header.frame_id = "laser_frame";

    // Example 360-degree scan geometry (1-degree increments)
    scan.angle_min = -static_cast<float>(M_PI);
    scan.angle_max = static_cast<float>(M_PI);
    scan.angle_increment = static_cast<float>(M_PI / 180.0);
    scan.time_increment = 0.0f;
    scan.scan_time = 0.1f;
    scan.range_min = 0.12f;
    scan.range_max = 12.0f;

    const size_t num_readings = static_cast<size_t>(
      std::round((scan.angle_max - scan.angle_min) / scan.angle_increment));
    scan.ranges.assign(num_readings, 2.5f);  // Replace with real sensor range readings

    publisher_->publish(scan);
  }

  rclcpp::TimerBase::SharedPtr timer_;
  rclcpp::Publisher<sensor_msgs::msg::LaserScan>::SharedPtr publisher_;
};

int main(int argc, char * argv[])
{
  rclcpp::init(argc, argv);
  rclcpp::spin(std::make_shared<LidarPub>());
  rclcpp::shutdown();
  return 0;
}