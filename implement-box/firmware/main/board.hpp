// What hangs on the processor. board.cpp: the real board. imitated.cpp: the end of a cable, for the trials without one.
#pragma once
#include "box.hpp"
#include "network.hpp"

#include "isobus/hardware_integration/can_hardware_plugin.hpp"

#include <memory>
#include <optional>

namespace board
{
	/// First of all: the relays go off
	void begin();
	/// How many relays there are, or outputs that do the same: 8 or 16
	std::size_t outputs();
	/// Bit 0 is the first. It asks them how they stand
	/// @returns whether they have done it
	bool relays(std::uint16_t on);
	/// What is wrong with the wire of one of them, if the board can notice that
	box::Fault fault(std::size_t output);
	/// What the sensor for the pressure lets through, if there is a plug for one
	std::optional<float> sensor_ma();
	/// From the sensor at the metering shaft, if there is a plug for its motor
	std::optional<box::Impulses> impulses();
	/// The sensor of the gate, if there is a plug for one: what it would give from exactly 5 V
	std::optional<float> gate_v();
	/// How much of its power the motor of the metering shaft gets, 0 to 1
	void shaft(float part);
	/// Which board of the box this is, 1 to 4: bridges on its inputs or its little switches say so
	std::uint8_t number();
	/// Whether the switch for "lowered" is closed, bouncing and all
	bool lowered();
	std::shared_ptr<isobus::CANHardwarePlugin> bus();
	/// How the chip of the network hangs on it
	network::Chip network();
	/// The box knows its settings now
	void began(const box::Box &implement);

	std::uint32_t now_ms();
}
