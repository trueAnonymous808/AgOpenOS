// Those who come to the box over the network: their sockets. What they say goes to the crossing.
#pragma once
#include "crossing.hpp"

#include <array>
#include <cstdint>
#include <optional>
#include <set>

namespace box
{
	class Guests
	{
	public:
		static constexpr std::uint16_t ADAPTER = aow::proemion::kDefaultPort; ///< 30000
		static constexpr std::uint16_t SCREEN = aow::link::kDefaultPort; ///< 2323

		/// @param[in] adapter,screen The ports, 0 for any that is free
		explicit Guests(Crossing &crossing, std::uint16_t adapter = ADAPTER, std::uint16_t screen = SCREEN);
		~Guests();
		Guests(const Guests &) = delete;
		Guests &operator=(const Guests &) = delete;

		/// Whether both doors are open
		bool ready() const;
		std::uint16_t port(Crossing::Door door) const;
		/// Again and again, from one thread. It waits a little while nothing happens
		void update();

	private:
		static int listen_at(std::uint16_t port);
		void let_in(Crossing::Door door);

		Crossing &crossing;
		std::array<int, 2> doors;
		std::set<int> inside;
	};

	/// AgOpenGPS and AgOpenWeb move all boards of a tractor to another network at once, with PGN 201
	/// @returns the first three numbers of the new address, if this is that message
	std::optional<std::array<std::uint8_t, 3>> new_network(const std::uint8_t *message, std::size_t size);
}
