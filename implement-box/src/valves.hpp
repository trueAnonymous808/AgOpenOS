// Which relays are on, so that the valves become what the sections want.
#pragma once
#include "settings.hpp"

#include <optional>
#include <utility>
#include <vector>

namespace box
{
	/// @details The first relay is bit 0. With one relay for a valve, relay i opens section i while it is on. With motors, relay
	/// 2i runs the motor of section i to open it and 2i + 1 to shut it; it runs its whole way every time, as it tells nobody
	/// where it stands. The relay of the main valve comes after them.
	class Valves
	{
	public:
		explicit Valves(const Settings &settings);

		/// @param[in] open The sections that shall be open now
		/// @param[in] elapsed_s Since the last call
		/// @returns the relays that are on
		std::uint32_t update(const std::vector<bool> &open, double elapsed_s);

		/// @brief Everything shut, at once: nothing that opens stays on. A motor begins to shut in the next update(), as it must
		/// not be turned round without a pause.
		std::uint32_t shut();

		/// The relays that shut everything without us, and for how long: for a board that hears nothing any more. With one relay for
		/// a valve there are none, as it shuts when its relay goes off.
		std::uint32_t alone() const;
		std::uint32_t alone_ms() const { return motors ? static_cast<std::uint32_t>(travel_s * 1000) : 0; }

		/// The sections that a relay has to do with, the first one and the one after the last: the main valve has to do with all
		std::pair<std::size_t, std::size_t> sections(std::size_t relay) const;
		/// Whether it is right that nothing flows while a relay is on: a motor stops by itself at the end of its way
		bool rests(std::size_t relay) const { return (relay < motor.size() * 2) || (regulator.has_value() && ((*regulator == relay) || (*regulator + 1 == relay))); }

		/// Whether a motor still runs. Before that the valves are not what the sections want
		bool moving() const;

	private:
		struct Motor
		{
			bool open = false;
			double pause_s = 0, left_s = 0;
		};
		std::uint32_t relays(const std::vector<bool> &open) const;

		const std::size_t count;
		const bool motors, mainValve;
		const double travel_s;
		const std::optional<std::size_t> regulator;
		std::vector<Motor> motor;
	};
}
