// The box on the board Waveshare ESP32-S3-ETH-8DI-8RO-C (the one with -C: it has a CAN bus). It has not run on one yet.
//
// The numbers of its pins are those of its maker, and of https://github.com/gunicsba/AgIsoRelayBlock, which runs on this board: that is
// where SDA and SCL were found to be the other way round than in the maker's drawing.
//   Relays 1 to 8    on a TCA9554 at the I2C address 0x20, SCL 41, SDA 42
//   Input 1          4, low when something flows: the switch for "lowered"
//   CAN              TX 17, RX 18
#include "box.hpp"
#include "steady.hpp"

#include "agiso_implement/implement_runtime.hpp"
#include "isobus/hardware_integration/can_hardware_interface.hpp"
#include "isobus/hardware_integration/twai_plugin.hpp"
#include "isobus/isobus/can_stack_logger.hpp"

#include "driver/gpio.h"
#include "driver/i2c_master.h"
#include "esp_log.h"
#include "esp_mac.h"
#include "esp_system.h"
#include "esp_task_wdt.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "nvs_flash.h"

#include <atomic>
#include <memory>

namespace
{
	constexpr const char *TAG = "box";
	constexpr gpio_num_t LOWERED = GPIO_NUM_4;

	std::uint32_t now_ms()
	{
		return static_cast<std::uint32_t>(esp_timer_get_time() / 1000);
	}

	class Relays
	{
	public:
		Relays()
		{
			i2c_master_bus_config_t lines = {};
			lines.i2c_port = I2C_NUM_0;
			lines.scl_io_num = GPIO_NUM_41;
			lines.sda_io_num = GPIO_NUM_42;
			lines.clk_source = I2C_CLK_SRC_DEFAULT;
			lines.glitch_ignore_cnt = 7;
			lines.flags.enable_internal_pullup = true;
			i2c_device_config_t it = {};
			it.dev_addr_length = I2C_ADDR_BIT_LEN_7;
			it.device_address = 0x20;
			it.scl_speed_hz = 100000;
			ESP_ERROR_CHECK(i2c_new_master_bus(&lines, &bus));
			ESP_ERROR_CHECK(i2c_master_bus_add_device(bus, &it, &expander));
		}

		/// They are told again twice a second, and asked how they stand: after a dip of its supply the expander has forgotten all
		bool set(std::uint8_t on)
		{
			if (!obey || (on != last) || (now_ms() - told_ms >= 500))
			{
				std::uint8_t pins = 0;
				obey = write(OUTPUT, on) && write(DIRECTION, 0) && read(PINS, pins) && (on == pins);
				if (!obey)
				{
					i2c_master_bus_reset(bus); // one that was disturbed holds the line down
				}
				last = on;
				told_ms = now_ms();
			}
			return obey;
		}

	private:
		static constexpr std::uint8_t PINS = 0, OUTPUT = 1, DIRECTION = 3; ///< Registers. The outputs go first: no pin flickers
		static constexpr int PATIENCE_MS = 5;

		bool write(std::uint8_t place, std::uint8_t value)
		{
			const std::uint8_t data[] = { place, value };
			return ESP_OK == i2c_master_transmit(expander, data, sizeof(data), PATIENCE_MS);
		}

		bool read(std::uint8_t place, std::uint8_t &value)
		{
			return ESP_OK == i2c_master_transmit_receive(expander, &place, 1, &value, 1, PATIENCE_MS);
		}

		i2c_master_bus_handle_t bus = nullptr;
		i2c_master_dev_handle_t expander = nullptr;
		std::uint8_t last = 0;
		std::uint32_t told_ms = 0;
		bool obey = false;
	};

	class Esp : public box::Board
	{
	public:
		explicit Esp(Relays &relaysToUse) :
		  outputs(relaysToUse)
		{
			gpio_config_t input = {};
			input.pin_bit_mask = 1ULL << LOWERED;
			input.mode = GPIO_MODE_INPUT;
			input.pull_up_en = GPIO_PULLUP_ENABLE;
			ESP_ERROR_CHECK(gpio_config(&input));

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

		bool relays(std::uint32_t on) override
		{
			return outputs.set(static_cast<std::uint8_t>(on));
		}

		bool contact() override
		{
			return lowered.update(0 == gpio_get_level(LOWERED), now_ms());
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
		Relays &outputs;
		box::Steady lowered{ 50 };
	};

	/// The CAN bus. The library's own driver stays silent for ever after a short circuit in the cable
	class Bus : public isobus::CANHardwarePlugin
	{
	public:
		std::string get_name() const override { return driver.get_name(); }
		bool get_is_valid() const override { return wanted; }

		void open() override
		{
			driver.open();
			wanted = true;
		}

		void close() override
		{
			wanted = false;
			driver.close();
		}

		bool read_frame(isobus::CANMessageFrame &frame) override
		{
			twai_status_info_t now = {};
			if (ESP_OK == twai_get_status_info(&now))
			{
				if (TWAI_STATE_RUNNING == now.state)
				{
					return driver.read_frame(frame);
				}
				if (TWAI_STATE_BUS_OFF == now.state)
				{
					twai_initiate_recovery(); // it listens until the bus was quiet for a while, and is stopped then
				}
				else if (TWAI_STATE_STOPPED == now.state)
				{
					twai_start();
				}
			}
			vTaskDelay(pdMS_TO_TICKS(100));
			return false;
		}

		bool write_frame(const isobus::CANMessageFrame &frame) override
		{
			twai_status_info_t now = {};
			return (ESP_OK == twai_get_status_info(&now)) && (TWAI_STATE_RUNNING == now.state) && driver.write_frame(frame);
		}

	private:
		static twai_general_config_t pins()
		{
			twai_general_config_t config = TWAI_GENERAL_CONFIG_DEFAULT(GPIO_NUM_17, GPIO_NUM_18, TWAI_MODE_NORMAL);
			config.tx_queue_len = 32;
			config.rx_queue_len = 64;
			return config;
		}

		const twai_general_config_t general = pins();
		const twai_timing_config_t timing = TWAI_TIMING_CONFIG_250KBITS();
		const twai_filter_config_t all = TWAI_FILTER_CONFIG_ACCEPT_ALL();
		isobus::TWAIPlugin driver{ &general, &timing, &all };
		std::atomic_bool wanted{ false };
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
}

extern "C" void app_main()
{
	// First of all: the expander does not notice when only the processor begins anew, and holds its relays as they were
	static Relays relays;
	if (!relays.set(0))
	{
		ESP_LOGE(TAG, "The relays do not answer");
	}
	static Log log;
	isobus::CANStackLogger::set_can_stack_logger_sink(&log);
	static Esp board(relays);
	static box::Box implement(board);
	ESP_LOGI(TAG, "Number %lu, %s", static_cast<unsigned long>(board.serial()), implement.ready() ? "set up" : "not set up yet");

	isobus::CANHardwareInterface::set_number_of_can_channels(1);
	isobus::CANHardwareInterface::assign_can_channel_frame_handler(0, std::make_shared<Bus>());
	isobus::CANHardwareInterface::start();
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
	while (!board.again)
	{
		runtime.update();
		esp_task_wdt_reset();
		vTaskDelay(pdMS_TO_TICKS(10));
	}
	relays.set(0);
	esp_restart();
}
