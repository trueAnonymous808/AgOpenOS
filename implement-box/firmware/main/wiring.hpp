// What the two boards that the box runs on have not in common. board.cpp finds out which one it is.
#pragma once
#include "hardware.hpp"
#include "network.hpp"

#include <cstdint>
#include <memory>
#include <optional>

namespace board
{
	class Wiring
	{
	public:
		virtual ~Wiring() = default;
		virtual const char *name() const = 0;
		virtual std::size_t outputs() const = 0;
		/// Bit 0 is the first @returns whether they have done it
		virtual bool relays(std::uint16_t on) = 0;
		virtual box::Fault fault(std::size_t) const { return box::Fault::None; }
		/// What the sensor for the pressure lets through. Nothing where there is no plug for one
		virtual std::optional<float> sensor_ma() const { return std::nullopt; }
		/// From the sensor at the metering shaft. Nothing where there is no plug for its motor
		virtual std::optional<box::Impulses> impulses() const { return std::nullopt; }
		/// The sensor of the gate, as if its supply were 5 V. Nothing where there is no plug for one
		virtual std::optional<float> gate_v() const { return std::nullopt; }
		/// How much of its power the motor of the metering shaft gets, 0 to 1
		virtual void shaft(float) {}
		/// How its bridges or its little switches stand at this moment: 1 to 4
		virtual std::uint8_t number() const = 0;
		/// Its W5500, the chip of the network
		virtual network::Chip network() const = 0;
	};

	/// @returns the board that was bought, or nothing if this is not one. It touches nothing that could be joined to something else
	std::unique_ptr<Wiring> bought();
	/// @returns our own (../../board), or nothing if this is not one. It must be asked after bought(), and touches nothing before it is sure
	std::unique_ptr<Wiring> own();
	/// The bought one, though its relays do not answer
	std::unique_ptr<Wiring> silent();
}
