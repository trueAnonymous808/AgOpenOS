// What the box needs of the thing that it runs on.
#pragma once
#include "faults.hpp"

#include <cstdint>
#include <optional>
#include <string>

namespace box
{
	constexpr const char *VERSION = "0.5.0";

	/// From the sensor at the metering shaft: how many since the board began, and when the last one came, by a clock that only goes on
	struct Impulses
	{
		static constexpr double MOST = 2000; ///< In a second. What comes faster is not told apart
		std::uint32_t count, last_us;
	};

	class Board
	{
	public:
		virtual ~Board() = default;
		virtual std::uint32_t serial() const = 0; ///< Another one on every board
		/// How many relays it has, or outputs that do the same: 8 or 16
		virtual std::size_t outputs() const { return RELAYS_OF_ONE; }
		/// Its own relays, bit 0 is the first. At once, it must not wait
		/// @returns whether they have done it. If not, nobody knows how the valves stand
		virtual bool relays(std::uint16_t on) = 0;
		/// What is wrong with the wire of one of them, if the board can notice that. Relays can not
		virtual Fault fault(std::size_t) const { return Fault::None; }
		virtual bool contact() = 0; ///< The switch for "lowered": whether its contact is closed
		/// What comes from the sensor for the pressure, 4 to 20 mA. Nothing if the board has no input for one
		virtual std::optional<float> sensor_ma() { return std::nullopt; }
		/// Nothing if the board has no input for them
		virtual std::optional<Impulses> impulses() { return std::nullopt; }
		/// What the sensor at the gate gives of its 5 V. Nothing if the board has no input for one
		virtual std::optional<float> gate_v() { return std::nullopt; }
		/// How strong the motor of the metering shaft is driven, 0 to 1. At once, it must not wait
		virtual void shaft(float) {}
		virtual std::string kept() = 0; ///< The settings, empty if there are none
		virtual bool keep(const std::string &settings) = 0;
		/// The box begins anew after this update(), with the settings that were kept. All relays are off then
		virtual void restart() = 0;
	};
}
