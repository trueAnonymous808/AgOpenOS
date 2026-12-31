// What hangs on the processor. board.cpp: the real board. imitated.cpp: the end of a cable, for the trials without one.
#pragma once
#include "box.hpp"

#include "isobus/hardware_integration/can_hardware_plugin.hpp"

#include <memory>

namespace board
{
	/// First of all: the relays go off
	/// @returns whether they have
	bool begin();
	/// Bit 0 is the first. It asks them how they stand
	/// @returns whether they have done it
	bool relays(std::uint8_t on);
	/// Which board of the box this is, 1 to 4: bridges on its inputs say so
	std::uint8_t number();
	/// Whether the switch for "lowered" is closed, bouncing and all
	bool lowered();
	std::shared_ptr<isobus::CANHardwarePlugin> bus();
	/// The box knows its settings now
	void began(const box::Box &implement);

	std::uint32_t now_ms();
}
