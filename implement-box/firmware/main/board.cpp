// The real board: finds out which one it is, and what both have in common. imitated.cpp stands in its place in the trials.
//   Input 1          4, low when its contact is closed: the switch for "lowered"
//   CAN              TX 17, RX 18
#include "board.hpp"
#include "wiring.hpp"

#include "isobus/hardware_integration/twai_plugin.hpp"

#include "driver/gpio.h"
#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

#include <atomic>

namespace
{
	constexpr gpio_num_t LOWERED = GPIO_NUM_4;
	std::unique_ptr<board::Wiring> wiring;

	/// The library's own driver stays silent for ever after a short circuit in the cable, and keeps for later what nobody takes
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
			if ((ESP_OK != twai_get_status_info(&now)) || (TWAI_STATE_RUNNING != now.state) || (alone && (0 != now.msgs_to_tx)))
			{
				return false; // the one that it is still sending found nobody yet
			}
			alone = !driver.write_frame(frame);
			if (alone)
			{
				twai_clear_transmit_queue(); // an old order must not reach the other boards when they are there again
			}
			return !alone;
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
		bool alone = false; ///< Nobody confirms a frame. Only the one thread that writes knows it
	};
}

namespace board
{
	void begin()
	{
		wiring = bought();
		if (!wiring)
		{
			wiring = own();
		}
		if (!wiring)
		{
			wiring = silent();
		}
		ESP_LOGI("box", "The board: %s", wiring->name());

		gpio_config_t input = {};
		input.pin_bit_mask = 1ULL << LOWERED;
		input.mode = GPIO_MODE_INPUT;
		input.pull_up_en = GPIO_PULLUP_ENABLE;
		ESP_ERROR_CHECK(gpio_config(&input));
	}

	std::size_t outputs()
	{
		return wiring->outputs();
	}

	bool relays(std::uint16_t on)
	{
		return wiring->relays(on);
	}

	box::Fault fault(std::size_t output)
	{
		return wiring->fault(output);
	}

	std::optional<float> sensor_ma()
	{
		return wiring->sensor_ma();
	}

	std::optional<box::Impulses> impulses()
	{
		return wiring->impulses();
	}

	std::optional<float> gate_v()
	{
		return wiring->gate_v();
	}

	void shaft(float part)
	{
		wiring->shaft(part);
	}

	std::uint8_t number()
	{
		std::uint8_t before = 0;
		for (int same = 0; same < 10;) // a tenth of a second long the same
		{
			const std::uint8_t it = wiring->number();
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

	network::Chip network()
	{
		return wiring->network();
	}

	void began(const box::Box &)
	{
	}
}
