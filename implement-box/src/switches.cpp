#include "switches.hpp"

namespace box
{
	const Switches::Wires Switches::WIRES = {
		{ 5, 3, 0, 17, 15, 13, 10, 8, 32, 34, 37, 39, 22, 24, 27, 29 },
		{ 7, 6, 2, 1, 18, 19, 12, 11, 35, 36, 20, 21, 25, 26, 30, 31 },
		{ 4, 16, 14, 9, 33, 38, 23, 28 },
		0x55AA
	};

	Switches::Switches(std::size_t outputsToUse) :
	  outputs((outputsToUse < MOST) ? outputsToUse : MOST)
	{
	}

	std::uint64_t Switches::registers(std::uint16_t on, std::uint32_t now_ms)
	{
		std::uint64_t bits = 0;
		for (std::size_t i = 0; i < outputs; i++)
		{
			Output &it = each[i];
			const bool high = 0 != ((on >> i) & 1U);
			const bool low = !high && (0 != ((on >> (i ^ 1U)) & 1U));
			if (!begun)
			{
				it.changed_ms = now_ms - DEAD_MS; // the registers were silent until now
			}
			const bool letsGo = (it.high && !high) || (it.low && !low);
			if (letsGo)
			{
				it.high = false;
				it.low = false;
			}
			const bool takes = !letsGo && ((high && !it.high) || (low && !it.low)) && (now_ms - it.changed_ms >= DEAD_MS);
			if (takes)
			{
				it.high = high;
				it.low = low;
			}
			if (letsGo || takes)
			{
				it.changed_ms = now_ms;
				it.fault = Fault::None; // what was wrong before is over, or shows again
				it.seen = Fault::None;
				it.times = 0;
			}
			bits |= (it.high ? (std::uint64_t{ 1 } << WIRES.high[i]) : 0) | (it.low ? (std::uint64_t{ 1 } << WIRES.low[i]) : 0);
		}
		begun = true;
		return bits | (std::uint64_t{ 1 } << WIRES.ask[asked / 2]);
	}

	void Switches::measured(std::uint32_t mA, std::uint32_t now_ms)
	{
		Output &it = each[asked];
		asked = (asked + 1) % outputs;
		if (!begun || (now_ms - it.changed_ms < SETTLE_MS))
		{
			return;
		}
		Fault now = Fault::None;
		if (it.high)
		{
			now = (mA < LEAST_MA) ? Fault::NoCurrent : ((mA >= MOST_MA) ? Fault::Short : Fault::None);
		}
		else if (mA >= OFF_MA)
		{
			now = Fault::StaysOn;
		}
		it.times = (now == it.seen) ? (it.times + 1) : 1;
		it.seen = now;
		if (it.times >= SURE)
		{
			it.times = SURE;
			it.fault = now;
		}
	}
}
