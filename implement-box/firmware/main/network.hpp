// The network cable to the tablet. The box has one fixed address there, as the other boards of a tractor have (steering .126, GNSS .120,
// machine .123), and it moves to another network with them.
#pragma once
#include "crossing.hpp"

#include <memory>

namespace network
{
	constexpr unsigned HERE = 140; ///< 192.168.5.140, until it is told of another network

	/// How a W5500 hangs on the processor: the pins
	struct Chip
	{
		int mosi, miso, clock, select, interrupt, reset;
	};

	/// It goes on by itself from here on. A box whose chip does not answer works over the ISOBUS cable all the same
	void begin(std::shared_ptr<box::Crossing> crossing, const Chip &chip);
}
