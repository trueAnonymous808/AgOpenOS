// A contact bounces when it closes and opens: it counts once it has stayed so for a while.
#pragma once
#include <cstdint>
#include <optional>

namespace box
{
	class Steady
	{
	public:
		explicit Steady(std::uint32_t forMs) :
		  for_ms(forMs)
		{
		}

		/// @param[in] now_ms A clock that may begin again at 0
		bool update(bool closed, std::uint32_t now_ms)
		{
			if (closed == state)
			{
				since_ms.reset();
			}
			else if (!since_ms.has_value())
			{
				since_ms = now_ms;
			}
			else if (now_ms - *since_ms >= for_ms)
			{
				state = closed;
				since_ms.reset();
			}
			return state;
		}

	private:
		const std::uint32_t for_ms;
		std::optional<std::uint32_t> since_ms; ///< It has been another than the state since then
		bool state = false;
	};
}
