// The box on an ESP32-S3. What hangs on the processor: board.hpp
#include "board.hpp"
#include "helper.hpp"
#include "network.hpp"
#include "steady.hpp"

#include "agiso_implement/implement_runtime.hpp"
#include "isobus/hardware_integration/can_hardware_interface.hpp"
#include "isobus/isobus/can_stack_logger.hpp"

#include "esp_heap_caps.h"
#include "esp_log.h"
#include "esp_mac.h"
#include "esp_system.h"
#include "esp_task_wdt.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "nvs_flash.h"

#include <vector>

namespace
{
	constexpr const char *TAG = "box";

	class Esp : public box::Board
	{
	public:
		Esp()
		{
			esp_err_t memory = nvs_flash_init();
			if ((ESP_ERR_NVS_NO_FREE_PAGES == memory) || (ESP_ERR_NVS_NEW_VERSION_FOUND == memory))
			{
				ESP_ERROR_CHECK(nvs_flash_erase()); // it can not be read any more: the box is as new, and says so
				memory = nvs_flash_init();
			}
			ESP_ERROR_CHECK(memory);
		}

		std::uint32_t serial() const override
		{
			std::uint8_t mac[8] = {};
			ESP_ERROR_CHECK(esp_efuse_mac_get_default(mac));
			return (static_cast<std::uint32_t>(mac[3]) << 16) | (static_cast<std::uint32_t>(mac[4]) << 8) | mac[5];
		}

		std::size_t outputs() const override { return board::outputs(); }
		box::Fault fault(std::size_t output) const override { return board::fault(output); }
		std::optional<float> sensor_ma() override { return board::sensor_ma(); }
		std::optional<box::Impulses> impulses() override { return board::impulses(); }
		std::optional<float> gate_v() override { return board::gate_v(); }
		void shaft(float part) override { board::shaft(part); }

		bool relays(std::uint16_t on) override
		{
			const bool did = board::relays(on);
			if (did != obeyed)
			{
				obeyed = did;
				ESP_LOGW(TAG, "%s", did ? "The relays answer" : "The relays do not answer");
			}
			return did;
		}

		bool contact() override
		{
			return lowered.update(board::lowered(), board::now_ms());
		}

		std::string kept() override
		{
			std::string text;
			nvs_handle_t memory;
			if (ESP_OK == nvs_open("box", NVS_READONLY, &memory))
			{
				std::size_t size = 0;
				if (ESP_OK == nvs_get_blob(memory, "settings", nullptr, &size))
				{
					text.resize(size);
					if (ESP_OK != nvs_get_blob(memory, "settings", text.data(), &size))
					{
						text.clear();
					}
				}
				nvs_close(memory);
			}
			return text;
		}

		bool keep(const std::string &settings) override
		{
			nvs_handle_t memory;
			if (ESP_OK != nvs_open("box", NVS_READWRITE, &memory))
			{
				return false;
			}
			const bool written = (ESP_OK == nvs_set_blob(memory, "settings", settings.data(), settings.size())) && (ESP_OK == nvs_commit(memory));
			nvs_close(memory);
			return written && (kept() == settings);
		}

		void restart() override { again = true; }

		bool again = false;

	private:
		box::Steady lowered{ 50 };
		bool obeyed = true;
	};

	class Log : public isobus::CANStackLogger
	{
	public:
		void sink_CAN_stack_log(LoggingLevel level, const std::string &text) override
		{
			if (level >= LoggingLevel::Warning)
			{
				ESP_LOGW(TAG, "%s", text.c_str());
			}
		}
	};

	/// How near it ever came to running out of memory, every 20 s
	void tell_memory()
	{
		static std::uint32_t told_ms = board::now_ms();
		if (board::now_ms() - told_ms < 20000)
		{
			return;
		}
		told_ms = board::now_ms();
		ESP_LOGI(TAG, "Memory never used: %u", static_cast<unsigned>(heap_caps_get_minimum_free_size(MALLOC_CAP_8BIT | MALLOC_CAP_INTERNAL)));
		std::vector<TaskStatus_t> tasks(uxTaskGetNumberOfTasks() + 4);
		tasks.resize(uxTaskGetSystemState(tasks.data(), tasks.size(), nullptr));
		for (const TaskStatus_t &task : tasks)
		{
			ESP_LOGI(TAG, "Stack never used: %s %u", task.pcTaskName, static_cast<unsigned>(task.usStackHighWaterMark));
		}
	}

	void open_bus(std::shared_ptr<isobus::CANHardwarePlugin> bus)
	{
		isobus::CANHardwareInterface::set_number_of_can_channels(1);
		isobus::CANHardwareInterface::assign_can_channel_frame_handler(0, std::move(bus));
		isobus::CANHardwareInterface::start();
	}
}

std::uint32_t board::now_ms()
{
	return static_cast<std::uint32_t>(esp_timer_get_time() / 1000);
}

extern "C" void app_main()
{
	// First of all: the relays do not notice when only the processor begins anew, and stay as they were
	board::begin();
	static Log log;
	isobus::CANStackLogger::set_can_stack_logger_sink(&log);
	static Esp esp;
	const std::uint8_t number = board::number();
	if (number > 1)
	{
		ESP_LOGI(TAG, "Number %lu, board %u of a box", static_cast<unsigned long>(esp.serial()), static_cast<unsigned>(number));
		open_bus(board::bus()); // the first one speaks over the network for all
		static box::Helper helper(esp, number);
		ESP_ERROR_CHECK(esp_task_wdt_add(nullptr));
		for (;;)
		{
			helper.update();
			esp_task_wdt_reset();
			tell_memory();
			vTaskDelay(pdMS_TO_TICKS(10));
		}
	}
	static box::Box implement(esp);
	ESP_LOGI(TAG, "Number %lu, %s", static_cast<unsigned long>(esp.serial()), implement.ready() ? "set up" : "not set up yet");
	board::began(implement);

	const auto crossing = std::make_shared<box::Crossing>(board::bus(), "Implement box", [](const std::string &what) { ESP_LOGI(TAG, "%s", what.c_str()); });
	open_bus(crossing);
	network::begin(crossing, board::network());
	static agiso::ImplementRuntime runtime(implement);
	if (!runtime.start(0))
	{
		for (const std::string &error : runtime.get_errors())
		{
			ESP_LOGE(TAG, "Missing: %s", error.c_str());
		}
		return; // with all relays off
	}

	ESP_ERROR_CHECK(esp_task_wdt_add(nullptr));
	while (!esp.again)
	{
		runtime.update();
		esp_task_wdt_reset();
		tell_memory();
		vTaskDelay(pdMS_TO_TICKS(10));
	}
	board::relays(0);
	esp_restart();
}
