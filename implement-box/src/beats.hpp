// The impulses of the metering shaft, out of what its wire does. The interrupt of the processor asks it at every step of the wire.
#pragma once
#include "hardware.hpp"

#include <cstdint>

namespace box
{
	/// A wire swings back and forth a few times where it goes from one level to the other. An impulse is a step down after the wire had been
	/// high for a while, and there are never more than 2000 in a second
	class Beats
	{
	public:
		static constexpr std::uint32_t HIGH_US = 50, APART_US = 250;

		/// @param isHigh what the wire is after the step @param us the time, which begins again at 0 after 71 minutes
		void step(bool isHigh, std::uint32_t us)
		{
			if (isHigh == high)
			{
				return; // up and down again, faster than it could be looked at
			}
			high = isHigh;
			if (high)
			{
				since_us = us;
			}
			else if ((us - since_us >= HIGH_US) && ((0 == it.count) || (us - it.last_us >= APART_US)))
			{
				it.count++;
				it.last_us = us;
			}
		}

		Impulses impulses() const { return it; }

	private:
		Impulses it{ 0, 0 };
		std::uint32_t since_us = 0;
		bool high = true;
	};
}
