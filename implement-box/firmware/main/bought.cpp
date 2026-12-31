// The board Waveshare ESP32-S3-ETH-8DI-8RO-C (the one with -C: it has a CAN bus). This has not run on one yet.
//
// The numbers of its pins are those of its maker, and of https://github.com/gunicsba/AgIsoRelayBlock, which runs on this board: that is
// where SDA and SCL were found to be the other way round than in the maker's drawing.
//   Relays 1 to 8    on a TCA9554 at the I2C address 0x20, SCL 41, SDA 42
//   Input 1          4, low when something flows: the switch for "lowered"
//   Input 7, 8       10, 11: a bridge to DGND at 7 makes it the second board of a box, at 8 the third, at both the fourth
//   CAN              TX 17, RX 18
//   Network          a W5500: MOSI 13, MISO 14, SCLK 15, CS 16, INT 12, RST 39
#include "board.hpp"
#include "wiring.hpp"

#include "driver/gpio.h"
#include "driver/i2c_master.h"
#include "esp_log.h"

namespace
{
	constexpr gpio_num_t ONE_MORE = GPIO_NUM_10, TWO_MORE = GPIO_NUM_11;
	constexpr std::uint8_t PINS = 0, OUTPUT = 1, DIRECTION = 3; // registers of the TCA9554
	constexpr std::uint16_t ADDRESS = 0x20;
	constexpr int PATIENCE_MS = 5;

	class Bought : public board::Wiring
	{
	public:
		Bought()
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
			it.device_address = ADDRESS;
			it.scl_speed_hz = 100000;
			ESP_ERROR_CHECK(i2c_new_master_bus(&config, &lines));
			ESP_ERROR_CHECK(i2c_master_bus_add_device(lines, &it, &expander));
		}

		~Bought() override
		{
			i2c_master_bus_rm_device(expander);
			i2c_del_master_bus(lines);
		}

		/// Whether the thing that switches the relays is there
		bool answers()
		{
			for (int i = 0; i < 3; i++)
			{
				if (ESP_OK == i2c_master_probe(lines, ADDRESS, PATIENCE_MS))
				{
					return true;
				}
				i2c_master_bus_reset(lines);
			}
			return false;
		}

		void begin()
		{
			relays(0);
			gpio_config_t input = {};
			input.pin_bit_mask = (1ULL << ONE_MORE) | (1ULL << TWO_MORE);
			input.mode = GPIO_MODE_INPUT;
			input.pull_up_en = GPIO_PULLUP_ENABLE;
			ESP_ERROR_CHECK(gpio_config(&input));
		}

		const char *name() const override { return "Waveshare, 8 relays"; }
		network::Chip network() const override { return { 13, 14, 15, 16, 12, 39 }; }
		std::size_t outputs() const override { return 8; }

		bool relays(std::uint16_t all) override
		{
			const std::uint8_t on = static_cast<std::uint8_t>(all);
			// They are told again twice a second: after a dip of its supply the expander has forgotten all
			if (!obey || (on != last) || (board::now_ms() - told_ms >= 500))
			{
				std::uint8_t pins = 0;
				obey = write(OUTPUT, on) && write(DIRECTION, 0) && read(PINS, pins) && (on == pins); // the direction last: no pin flickers
				if (!obey)
				{
					i2c_master_bus_reset(lines); // one that was disturbed holds the line down
				}
				last = on;
				told_ms = board::now_ms();
			}
			return obey;
		}

		std::uint8_t number() const override
		{
			return static_cast<std::uint8_t>(1 + ((0 == gpio_get_level(ONE_MORE)) ? 1 : 0) + ((0 == gpio_get_level(TWO_MORE)) ? 2 : 0));
		}

	private:
		bool write(std::uint8_t place, std::uint8_t value)
		{
			const std::uint8_t data[] = { place, value };
			return ESP_OK == i2c_master_transmit(expander, data, sizeof(data), PATIENCE_MS);
		}

		bool read(std::uint8_t place, std::uint8_t &value)
		{
			return ESP_OK == i2c_master_transmit_receive(expander, &place, 1, &value, 1, PATIENCE_MS);
		}

		i2c_master_bus_handle_t lines = nullptr;
		i2c_master_dev_handle_t expander = nullptr;
		std::uint8_t last = 0;
		std::uint32_t told_ms = 0;
		bool obey = false;
	};
}

std::unique_ptr<board::Wiring> board::bought()
{
	auto it = std::make_unique<Bought>();
	if (!it->answers())
	{
		return nullptr;
	}
	it->begin();
	return it;
}

std::unique_ptr<board::Wiring> board::silent()
{
	auto it = std::make_unique<Bought>();
	it->begin();
	return it;
}
