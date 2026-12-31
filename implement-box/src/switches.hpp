// The outputs of our own board (../board): transistors in place of relays, and what they tell of their wires.
#pragma once
#include "faults.hpp"

#include <array>

namespace box
{
	/// @details Every output has a switch to 12 V and one to ground. When it is off and its partner is on, it goes to ground: so a motor
	/// between the two runs one way or the other, as between two relays, and a plain valve between an output and ground works with the
	/// same program. The first two outputs are partners, the next two, and so on.
	///
	/// The switches hang on five shift registers in a row. All tell their current over one common wire, so they are asked in turn.
	class Switches
	{
	public:
		static constexpr std::size_t MOST = 16, BITS = 40;
		static constexpr std::uint32_t DEAD_MS = 5;     ///< An output lets go of one side before it takes the other
		static constexpr std::uint32_t SETTLE_MS = 200; ///< A coil takes its current only slowly, and the switch forgets a short circuit after 0.1 s
		static constexpr std::uint32_t LEAST_MA = 30, MOST_MA = 4300, OFF_MA = 1500;
		static constexpr int SURE = 3; ///< So often the same is a fault

		/// Where they hang: the number of the bit, 0 is QA of the first register. board/design.py decides that
		struct Wires
		{
			std::array<std::uint8_t, MOST> high, low;
			std::array<std::uint8_t, MOST / 2> ask;
			std::uint16_t second; ///< Those that are the second one of their switch: some switches lie the other way round on the board
		};
		static const Wires WIRES;

		/// @param[in] outputs 8 or 16
		explicit Switches(std::size_t outputs);

		/// @returns what the registers have to hold now
		std::uint64_t registers(std::uint16_t on, std::uint32_t now_ms);
		/// Whether the second one of a switch is asked. The line that chooses goes to all of them
		bool second() const { return 0 != ((WIRES.second >> asked) & 1U); }
		/// @param[in] mA What the common wire said of the output that the last registers() asked. The next one is asked then
		void measured(std::uint32_t mA, std::uint32_t now_ms);

		Fault fault(std::size_t output) const { return (output < outputs) ? each[output].fault : Fault::None; }

	private:
		struct Output
		{
			bool high = false, low = false;
			std::uint32_t changed_ms = 0; ///< When it last let go or took
			Fault fault = Fault::None, seen = Fault::None;
			int times = 0;
		};
		const std::size_t outputs;
		std::array<Output, MOST> each{};
		std::size_t asked = 0;
		bool begun = false;
	};
}
