// Instead of the board, for the trials in an imitation of the processor, which has no CAN bus and no relays, but a network: its second serial port
// carries all of it to tests/vm/box_link.py. A record is 0xA5, a letter, a number of 4 bytes, how much there is, 8 bytes, and their sum.
//   From here:   c a frame, r the relays (bit 0 is the first), n which board of a box it is, p it begins (whether it is set up, how many sections), s a section (its middle, its width, in mm)
//   To here:     c a frame, n the number of the board (and 256 if it has 16 outputs), f what is wrong with the wire of an output (and 256 times what: 1 no current,
//                2 short, 3 stays on, 0 nothing any more), o the switch for "lowered", x its relays do not answer, b whether the cable is plugged in
#include "board.hpp"

#include "driver/uart.h"
#include "esp_err.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

#include <array>
#include <atomic>
#include <cstring>

namespace
{
	constexpr uart_port_t LINK = UART_NUM_1;
	constexpr std::size_t RECORD = 16;
	std::atomic_bool closed{ false }, broken{ false }, plugged{ true };
	std::array<std::atomic<box::Fault>, 16> faults{};
	std::size_t many = 8;
	std::uint16_t last = 0;

	std::uint8_t sum(const std::uint8_t *record)
	{
		std::uint8_t all = 0;
		for (std::size_t i = 0; i < RECORD - 1; i++)
		{
			all = static_cast<std::uint8_t>(all + record[i]);
		}
		return all;
	}

	void send(char what, std::uint32_t number, const void *data = "", std::uint8_t size = 0)
	{
		std::uint8_t record[RECORD] = { 0xA5, static_cast<std::uint8_t>(what) };
		std::memcpy(record + 2, &number, 4);
		record[6] = size;
		std::memcpy(record + 7, data, size);
		record[RECORD - 1] = sum(record);
		uart_write_bytes(LINK, record, RECORD);
	}

	/// Takes the next record from the cable, and the orders among them
	/// @returns whether it is a frame, or the number of the board
	class Reader
	{
	public:
		char next(isobus::CANMessageFrame &frame, std::uint32_t &number)
		{
			const int got = uart_read_bytes(LINK, record + have, RECORD - have, pdMS_TO_TICKS(100));
			have += (got > 0) ? static_cast<std::size_t>(got) : 0;
			if (have < RECORD)
			{
				return 0;
			}
			if ((0xA5 != record[0]) || (sum(record) != record[RECORD - 1]) || (record[6] > 8))
			{
				std::memmove(record, record + 1, --have); // a piece was lost while it began anew
				return 0;
			}
			have = 0;
			std::memcpy(&number, record + 2, 4);
			switch (record[1])
			{
				case 'c':
					frame.identifier = number;
					frame.isExtendedFrame = true;
					frame.dataLength = record[6];
					std::memset(frame.data, 0, sizeof(frame.data));
					std::memcpy(frame.data, record + 7, record[6]);
					return 'c';
				case 'n':
					return 'n';
				case 'f':
					faults[number % faults.size()] = static_cast<box::Fault>((number >> 8) & 3U);
					break;
				case 'o':
					closed = (0 != number);
					break;
				case 'x':
					broken = (0 != number);
					break;
				case 'b':
					plugged = (0 != number);
					break;
			}
			return 0;
		}

	private:
		std::uint8_t record[RECORD] = {};
		std::size_t have = 0;
	};
	Reader reader; ///< Of one thread at a time: the first question is over when the bus begins

	class Bus : public isobus::CANHardwarePlugin
	{
	public:
		std::string get_name() const override { return "Imitated"; }
		bool get_is_valid() const override { return true; }
		void open() override {}
		void close() override {}

		bool read_frame(isobus::CANMessageFrame &frame) override
		{
			std::uint32_t number = 0;
			return 'c' == reader.next(frame, number);
		}

		bool write_frame(const isobus::CANMessageFrame &frame) override
		{
			if (!plugged)
			{
				vTaskDelay(pdMS_TO_TICKS(100)); // as the board: nobody takes its frames, and its queue is full
				return false;
			}
			send('c', frame.identifier, frame.data, frame.dataLength);
			return true;
		}
	};
}

namespace board
{
	void begin()
	{
		uart_config_t config = {};
		config.baud_rate = 921600;
		config.data_bits = UART_DATA_8_BITS;
		config.parity = UART_PARITY_DISABLE;
		config.stop_bits = UART_STOP_BITS_1;
		config.flow_ctrl = UART_HW_FLOWCTRL_DISABLE;
		config.source_clk = UART_SCLK_DEFAULT;
		ESP_ERROR_CHECK(uart_driver_install(LINK, 16384, 4096, 0, nullptr, 0));
		ESP_ERROR_CHECK(uart_param_config(LINK, &config));
		ESP_ERROR_CHECK(uart_set_rx_full_threshold(LINK, 1));
	}

	std::size_t outputs()
	{
		return many;
	}

	box::Fault fault(std::size_t output)
	{
		return faults[output % faults.size()];
	}

	std::optional<float> sensor_ma()
	{
		return std::nullopt;
	}

	std::optional<box::Impulses> impulses()
	{
		return std::nullopt;
	}

	std::optional<float> gate_v()
	{
		return std::nullopt;
	}

	void shaft(float)
	{
	}

	bool relays(std::uint16_t on)
	{
		if (!broken && (on != last))
		{
			last = on;
			send('r', on);
		}
		return !broken;
	}

	std::uint8_t number()
	{
		// All that came over the bus while it began stands before the answer, and may be hundreds of frames
		send('n', 0);
		for (std::uint32_t asked_ms = now_ms();;)
		{
			isobus::CANMessageFrame frame;
			std::uint32_t it = 1;
			if ('n' == reader.next(frame, it))
			{
				many = (0 != (it & 256U)) ? 16 : 8;
				return static_cast<std::uint8_t>(it);
			}
			if (now_ms() - asked_ms > 1000)
			{
				asked_ms = now_ms();
				send('n', 0);
			}
		}
	}

	bool lowered()
	{
		return closed;
	}

	std::shared_ptr<isobus::CANHardwarePlugin> bus()
	{
		return std::make_shared<Bus>();
	}

	network::Chip network()
	{
		return {}; // it has another one, which needs no pins
	}

	void began(const box::Box &implement)
	{
		const agiso::Geometry geometry = implement.geometry();
		const std::uint8_t count = static_cast<std::uint8_t>(geometry.sections.size());
		send('p', implement.ready() ? 1 : 0, &count, 1);
		std::int32_t left = -geometry.width_mm() / 2;
		for (const agiso::Section &section : geometry.sections)
		{
			const std::int32_t width = section.width_mm;
			send('s', static_cast<std::uint32_t>(left + width / 2), &width, 4);
			left += width;
		}
	}
}
