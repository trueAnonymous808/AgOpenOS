// How our own board tells its shift registers what they have to hold.
#pragma once
#include <cstddef>
#include <cstdint>

namespace box
{
	/// @details The registers stand in a row, and what falls out of the last one comes back to the processor. So the word is sent twice: the
	/// second time the first one comes back, and only if it did so whole do the registers show it to the switches. A broken register or
	/// a disturbance never moves a valve.
	/// @tparam Pins data(bool), clock(bool), latch(bool), and bool back(): one line each, and each has to last long enough
	template<class Pins>
	class Chain
	{
	public:
		explicit Chain(Pins &pinsToUse) :
		  pins(pinsToUse)
		{
		}

		/// @param[in] word bit 0 is the first output of the first register, @param[in] bits how many outputs there are
		/// @returns whether the registers show it now. If not, they show what they did before. One spark on the wires is not enough for that
		bool show(std::uint64_t word, std::size_t bits)
		{
			shift(word, bits);
			for (int i = 0; i < TRIES; i++)
			{
				if (word == shift(word, bits))
				{
					pins.latch(true);
					pins.latch(false);
					return true;
				}
			}
			return false;
		}

	private:
		static constexpr int TRIES = 3;

		std::uint64_t shift(std::uint64_t word, std::size_t bits)
		{
			std::uint64_t before = 0;
			for (std::size_t i = bits; i-- > 0;)
			{
				before |= pins.back() ? (std::uint64_t{ 1 } << i) : 0;
				pins.data(0 != ((word >> i) & 1U));
				pins.clock(true);
				pins.clock(false);
			}
			return before;
		}

		Pins &pins;
	};
}
