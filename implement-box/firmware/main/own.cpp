// Our own board (../../board): 8 or 16 outputs with transistors. Nobody has built one yet, so this has not run on one either.
//
//   The outputs      on five 74HCT595 in a row: DATA 11, CLOCK 12, LATCH 10, and what falls out of the last one 13
//   ALIVE            9: the outputs go silent 0.2 s after it has moved for the last time, whatever the program does
//   ENABLE           14, high: the outputs may speak at all
//   SEL              21: which of the two outputs of a switch tells its current
//   AMPS             5 and 6, the same wire twice: 5 for much, 6 for little. 1 mV is 1.5 mA
//   VOLTS            7: a 11th of the 12 V
//   EIGHT            16, low on the board with 8 outputs
//   NUMBER           1, 2: the little switches, low when they are on
//   PRESSURE         3: the sensor for the pressure, 4 to 20 mA through 68 ohm. None of the inputs that the processor looks at when it starts
//                    needs it, as long as nobody has burned the fuse for that
//   STATUS           47: the lamp
//   The network      a W5500: MOSI 35, MISO 37, SCLK 36, CS 38, INT 8, RST 48
#include "board.hpp"
#include "chain.hpp"
#include "switches.hpp"
#include "wiring.hpp"

#include "driver/gpio.h"
#include "esp_adc/adc_cali.h"
#include "esp_adc/adc_cali_scheme.h"
#include "esp_adc/adc_oneshot.h"
#include "esp_err.h"
#include "esp_rom_sys.h"

namespace
{
	constexpr gpio_num_t LATCH = GPIO_NUM_10, DATA = GPIO_NUM_11, CLOCK = GPIO_NUM_12, BACK = GPIO_NUM_13, ALIVE = GPIO_NUM_9;
	constexpr gpio_num_t ENABLE = GPIO_NUM_14, SEL = GPIO_NUM_21, EIGHT = GPIO_NUM_16, STATUS = GPIO_NUM_47;
	constexpr gpio_num_t ONE_MORE = GPIO_NUM_1, TWO_MORE = GPIO_NUM_2, MUCH = GPIO_NUM_5, LITTLE = GPIO_NUM_6, PRESSURE = GPIO_NUM_3;
	constexpr gpio_num_t SCL = GPIO_NUM_41, SDA = GPIO_NUM_42; // of the other board. On this one nothing hangs on them
	constexpr float SHUNT_OHM = 68;
	constexpr std::uint32_t LEAST_MV = 6000; ///< Below that no valve moves: the box hangs on the USB cable alone, or its fuse is blown
	constexpr std::uint32_t WAIT_MS = 2;     ///< The current takes a moment to stand on the wire

	void pins(std::uint64_t which, gpio_mode_t mode, bool up = false, bool down = false)
	{
		gpio_config_t it = {};
		it.pin_bit_mask = which;
		it.mode = mode;
		it.pull_up_en = up ? GPIO_PULLUP_ENABLE : GPIO_PULLUP_DISABLE;
		it.pull_down_en = down ? GPIO_PULLDOWN_ENABLE : GPIO_PULLDOWN_DISABLE;
		ESP_ERROR_CHECK(gpio_config(&it));
	}

	constexpr std::uint64_t bit(gpio_num_t pin)
	{
		return 1ULL << pin;
	}

	struct Lines
	{
		void data(bool high) { set(DATA, high); }
		void clock(bool high) { set(CLOCK, high); }
		void latch(bool high) { set(LATCH, high); }
		bool back() { return 0 != gpio_get_level(BACK); }

	private:
		static void set(gpio_num_t pin, bool high)
		{
			gpio_set_level(pin, high ? 1 : 0);
			esp_rom_delay_us(1); // the way back goes over two resistors and is the slowest
		}
	};

	/// One of the wires that are measured
	class Meter
	{
	public:
		Meter(adc_oneshot_unit_handle_t unitToUse, adc_channel_t channelToUse, adc_atten_t range) :
		  unit(unitToUse), channel(channelToUse)
		{
			adc_oneshot_chan_cfg_t how = {};
			how.atten = range;
			how.bitwidth = ADC_BITWIDTH_12;
			ESP_ERROR_CHECK(adc_oneshot_config_channel(unit, channel, &how));
			adc_cali_curve_fitting_config_t curve = {};
			curve.unit_id = ADC_UNIT_1;
			curve.chan = channel;
			curve.atten = range;
			curve.bitwidth = ADC_BITWIDTH_12;
			ESP_ERROR_CHECK(adc_cali_create_scheme_curve_fitting(&curve, &scale));
		}

		std::uint32_t mv() const
		{
			int all = 0;
			for (int i = 0; i < 4; i++)
			{
				int raw = 0, one = 0;
				if ((ESP_OK == adc_oneshot_read(unit, channel, &raw)) && (ESP_OK == adc_cali_raw_to_voltage(scale, raw, &one)))
				{
					all += one;
				}
			}
			return static_cast<std::uint32_t>(all / 4);
		}

	private:
		adc_oneshot_unit_handle_t unit;
		adc_channel_t channel;
		adc_cali_handle_t scale = nullptr;
	};

	adc_oneshot_unit_handle_t converter()
	{
		adc_oneshot_unit_init_cfg_t how = {};
		how.unit_id = ADC_UNIT_1;
		adc_oneshot_unit_handle_t it = nullptr;
		ESP_ERROR_CHECK(adc_oneshot_new_unit(&how, &it));
		return it;
	}

	class Own : public board::Wiring
	{
	public:
		explicit Own(std::size_t outputsToUse) :
		  many(outputsToUse), switches(outputsToUse)
		{
		}

		const char *name() const override { return (16 == many) ? "our own, 16 outputs" : "our own, 8 outputs"; }
		std::size_t outputs() const override { return many; }
		network::Chip network() const override { return { 35, 37, 36, 38, 8, 48 }; }

		bool relays(std::uint16_t on) override
		{
			const std::uint32_t now = board::now_ms();
			if (now - asked_ms >= WAIT_MS)
			{
				if (shown)
				{
					const std::uint32_t low = little.mv();
					switches.measured(((low < 800) ? low : much.mv()) * 3 / 2, now);
				}
				gpio_set_level(SEL, switches.second() ? 1 : 0);
				asked_ms = now;
			}
			shown = chain.show(switches.registers(on, now), box::Switches::BITS);
			gpio_set_level(ENABLE, shown ? 1 : 0);
			gpio_set_level(ALIVE, (awake = !awake) ? 1 : 0);
			const bool well = shown && (volts.mv() * 11 >= LEAST_MV);
			gpio_set_level(STATUS, (well || (0 == (now / 200) % 2)) ? 1 : 0);
			return well;
		}

		box::Fault fault(std::size_t output) const override { return switches.fault(output); }

		std::optional<float> sensor_ma() const override { return static_cast<float>(pressure.mv()) / SHUNT_OHM; }

		std::uint8_t number() const override
		{
			return static_cast<std::uint8_t>(1 + ((0 == gpio_get_level(ONE_MORE)) ? 1 : 0) + ((0 == gpio_get_level(TWO_MORE)) ? 2 : 0));
		}

	private:
		const std::size_t many;
		box::Switches switches;
		Lines lines;
		box::Chain<Lines> chain{ lines };
		adc_oneshot_unit_handle_t unit = converter();
		Meter much{ unit, ADC_CHANNEL_4, ADC_ATTEN_DB_12 }, little{ unit, ADC_CHANNEL_5, ADC_ATTEN_DB_0 }, volts{ unit, ADC_CHANNEL_6, ADC_ATTEN_DB_0 };
		Meter pressure{ unit, static_cast<adc_channel_t>(PRESSURE - 1), ADC_ATTEN_DB_6 }; // the channels of this converter are the pins from 1 on
		std::uint32_t asked_ms = 0;
		bool shown = false, awake = false;
	};
}

std::unique_ptr<board::Wiring> board::own()
{
	// On the bought board other things drive some of these pins. So first only a look, and nothing is driven: there resistors to 3.3 V hang
	// on 5 and 6, where this one has a resistor to ground, and on SCL and SDA. Here nothing hangs on those two, so they go wherever they
	// are pulled. That they are low is not enough: a chip of the bought board can hold them down
	pins(bit(MUCH) | bit(LITTLE), GPIO_MODE_INPUT, true, false);
	pins(bit(SCL) | bit(SDA), GPIO_MODE_INPUT, true, false);
	esp_rom_delay_us(1000);
	bool it_is = (0 == gpio_get_level(MUCH)) && (0 == gpio_get_level(LITTLE)) && (0 != gpio_get_level(SCL)) && (0 != gpio_get_level(SDA));
	pins(bit(SCL) | bit(SDA), GPIO_MODE_INPUT, false, true);
	esp_rom_delay_us(1000);
	it_is = it_is && (0 == gpio_get_level(SCL)) && (0 == gpio_get_level(SDA));
	pins(bit(SCL) | bit(SDA) | bit(MUCH) | bit(LITTLE), GPIO_MODE_INPUT);
	if (!it_is)
	{
		return nullptr;
	}
	gpio_set_level(ENABLE, 0); // silent, until the registers hold what they should
	pins(bit(ENABLE) | bit(ALIVE) | bit(DATA) | bit(CLOCK) | bit(LATCH) | bit(SEL) | bit(STATUS), GPIO_MODE_OUTPUT);
	pins(bit(BACK), GPIO_MODE_INPUT);
	pins(bit(EIGHT) | bit(ONE_MORE) | bit(TWO_MORE), GPIO_MODE_INPUT, true, false);
	esp_rom_delay_us(1000);
	auto board = std::make_unique<Own>((0 == gpio_get_level(EIGHT)) ? 8 : 16);
	board->relays(0);
	return board;
}
