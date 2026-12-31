// What a board notices at its outputs, and what the box keeps of it.
#pragma once
#include "settings.hpp"

#include <array>

namespace box
{
	/// The worst one last
	enum class Fault : std::uint8_t
	{
		None,
		NoCurrent, ///< It is on and nothing flows: a wire is broken or pulled out
		Short,     ///< It is on and far too much flows: the board has switched it off by itself
		StaysOn    ///< It is off, and there are 12 V on its wire all the same
	};

	/// @details A valve that was switched off because of its wire has nothing wrong with it any more, as far as anybody can measure. Why
	/// it is off must be read all the same, until it is tried again.
	class Faults
	{
	public:
		/// @param[in] on Whether that relay is on, @param[in] fault what its board says of it at that moment
		/// @returns whether its valve must be switched off, as it does not do what the page and the map say
		bool notice(std::size_t relay, bool on, Fault fault)
		{
			if (relay >= RELAYS)
			{
				return false;
			}
			Fault &it = faults[relay];
			if (on || (Fault::StaysOn == fault) || (Fault::StaysOn == it))
			{
				it = fault;
			}
			return on && ((Fault::NoCurrent == fault) || (Fault::Short == fault));
		}

		Fault of(std::size_t relay) const { return (relay < RELAYS) ? faults[relay] : Fault::None; }

	private:
		std::array<Fault, RELAYS> faults{};
	};
}
