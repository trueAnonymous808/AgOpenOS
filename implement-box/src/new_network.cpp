#include "guests.hpp"

#include <algorithm>
#include <iterator>

namespace box
{
	std::optional<std::array<std::uint8_t, 3>> new_network(const std::uint8_t *message, std::size_t size)
	{
		// 80 81 7F C9 5 C9 C9 a b c, and a sum that AgIO does not calculate anew: so nobody checks it
		static constexpr std::uint8_t HEAD[] = { 0x80, 0x81, 0x7F, 0xC9, 5, 0xC9, 0xC9 };
		if ((size != sizeof(HEAD) + 4) || !std::equal(std::begin(HEAD), std::end(HEAD), message))
		{
			return std::nullopt;
		}
		const std::uint8_t *network = message + sizeof(HEAD);
		if ((0 == network[0]) || (127 == network[0]) || (network[0] >= 224))
		{
			return std::nullopt;
		}
		return std::array<std::uint8_t, 3>{ network[0], network[1], network[2] };
	}
}
