// The board Waveshare ESP32-S3-ETH-8DI-8RO-C (the one with -C: it has a CAN bus). This has not run on one yet.
//
// The numbers of its pins are those of its maker, and of https://github.com/gunicsba/AgIsoRelayBlock, which runs on this board: that is
// where SDA and SCL were found to be the other way round than in the maker's drawing.
//   Relays 1 to 8    on a TCA9554 at the I2C address 0x20, SCL 41, SDA 42
//   Input 1          4, low when something flows: the switch for "lowered"
//   Input 7, 8       10, 11: a bridge to DGND at 7 makes it the second board of a box, at 8 the third, at both the fourth
//   CAN              TX 17, RX 18
#include "board.hpp"

#include "isobus/hardware_integration/twai_plugin.hpp"

#include "driver/gpio.h"
#include "driver/i2c_master.h"
#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

#include <atomic>

namespace
{
	constexpr gpio_num_t LOWERED = GPIO_NUM_4, ONE_MORE = GPIO_NUM_10, TWO_MORE = GPIO_NUM_11;

	constexpr std::uint8_t PINS = 0, OUTPUT = 1, DIRECTION = 3; // registers of the TCA9554
	constexpr int PATIENCE_MS = 5;
	i2c_master_bus_handle_t lines = nullptr;
	i2c_master_dev_handle_t expander = nullptr;
	std::uint8_t last = 0;
	std::uint32_t told_ms = 0;
	bool obey = false;

	bool write(std::uint8_t place, std::uint8_t value)
	{
		const std::uint8_t data[] = { place, value };
		return ESP_OK == i2c_master_transmit(expander, data, sizeof(data), PATIENCE_MS);
	}

	bool read(std::uint8_t place, std::uint8_t &value)
	{
		return ESP_OK == i2c_master_transmit_receive(expander, &place, 1, &value, 1, PATIENCE_MS);
	}

	/// The library's own driver stays silent for ever after a short circuit in the cable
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
}

namespace board
{
	bool begin()
	{
		esp_log_level_set("i2c.master", ESP_LOG_NONE); // relays that do not answer are told once, in app_main.cpp
		i2c_master_bus_config_t config = {};
		config.i2c_port = I2C_NUM_0;
		config.scl_io_num = GPIO_NUM_41;
		config.sda_io_num = GPIO_NUM_42;
		config.clk_source = I2C_CLK_SRC_DEFAULT;
		config.glitch_ignore_cnt = 7;
		config.flags.enable_internal_pullup = true;
		i2c_device_config_t it = {};
		it.dev_addr_length = I2C_ADDR_BIT_LEN_7;
		it.device_address = 0x20;
		it.scl_speed_hz = 100000;
		ESP_ERROR_CHECK(i2c_new_master_bus(&config, &lines));
		ESP_ERROR_CHECK(i2c_master_bus_add_device(lines, &it, &expander));
		const bool off = relays(0);

		gpio_config_t input = {};
		input.pin_bit_mask = (1ULL << LOWERED) | (1ULL << ONE_MORE) | (1ULL << TWO_MORE);
		input.mode = GPIO_MODE_INPUT;
		input.pull_up_en = GPIO_PULLUP_ENABLE;
		ESP_ERROR_CHECK(gpio_config(&input));
		return off;
	}

	bool relays(std::uint8_t on)
	{
		// They are told again twice a second: after a dip of its supply the expander has forgotten all
		if (!obey || (on != last) || (now_ms() - told_ms >= 500))
		{
			std::uint8_t pins = 0;
			obey = write(OUTPUT, on) && write(DIRECTION, 0) && read(PINS, pins) && (on == pins); // the direction last: no pin flickers
			if (!obey)
			{
				i2c_master_bus_reset(lines); // one that was disturbed holds the line down
			}
			last = on;
			told_ms = now_ms();
		}
		return obey;
	}

	std::uint8_t number()
	{
		std::uint8_t before = 0;
		for (int same = 0; same < 10;) // a tenth of a second long the same
		{
			const std::uint8_t it = static_cast<std::uint8_t>(1 + ((0 == gpio_get_level(ONE_MORE)) ? 1 : 0) + ((0 == gpio_get_level(TWO_MORE)) ? 2 : 0));
			same = (it == before) ? (same + 1) : 0;
			before = it;
			vTaskDelay(pdMS_TO_TICKS(10));
		}
		return before;
	}

	bool lowered()
	{
		return 0 == gpio_get_level(LOWERED);
	}

	std::shared_ptr<isobus::CANHardwarePlugin> bus()
	{
		return std::make_shared<Bus>();
	}

	void began(const box::Box &)
	{
	}
}
