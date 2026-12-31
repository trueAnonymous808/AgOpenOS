// What the box needs of the thing that it runs on.
#pragma once
#include <cstdint>
#include <string>

namespace box
{
	constexpr const char *VERSION = "0.2.0";

	class Board
	{
	public:
		virtual ~Board() = default;
		virtual std::uint32_t serial() const = 0; ///< Another one on every board
		/// Its own relays, bit 0 is the first. At once, it must not wait
		/// @returns whether they have done it. If not, nobody knows how the valves stand
		virtual bool relays(std::uint8_t on) = 0;
		virtual bool contact() = 0; ///< The switch for "lowered": whether its contact is closed
		virtual std::string kept() = 0; ///< The settings, empty if there are none
		virtual bool keep(const std::string &settings) = 0;
		/// The box begins anew after this update(), with the settings that were kept. All relays are off then
		virtual void restart() = 0;
	};
}
