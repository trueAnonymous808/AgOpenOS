#include "panels.hpp"

#include <algorithm>

namespace box
{
	namespace
	{
		constexpr std::uint8_t IS_ORDER = 0xB0, IS_ANSWER = 0xA0;
		constexpr std::uint32_t UNIT_MS = 200, GONE_MS = 1500, TWICE_MS = 2000;

		std::uint8_t of(std::uint32_t relays, std::size_t other)
		{
			return static_cast<std::uint8_t>(relays >> (RELAYS_OF_ONE * (other + 1)));
		}

		/// @returns 0xFF if the message is none of ours: other makers may use these numbers, too
		std::uint8_t number_in(const Frame &frame, std::uint8_t kind)
		{
			const std::uint8_t number = static_cast<std::uint8_t>(frame[0] - kind);
			return (('I' == frame[6]) && ('B' == frame[7]) && (number >= 1) && (number <= OTHERS)) ? number : 0xFF;
		}

		bool within(const std::optional<std::uint32_t> &then, std::uint32_t now_ms, std::uint32_t ms)
		{
			return then.has_value() && (now_ms - then.value() < ms);
		}
	}

	std::uint8_t Marks::next(std::uint32_t now_ms)
	{
		last++;
		return again(now_ms);
	}

	std::uint8_t Marks::again(std::uint32_t now_ms)
	{
		given_ms[last] = now_ms;
		return last;
	}

	bool Marks::isFresh(std::uint8_t mark, std::uint32_t now_ms) const
	{
		return within(given_ms[mark], now_ms, PATIENCE_MS);
	}

	// --- The first board ---------------------------------------------------------------------------

	bool Panels::Other::isThere(std::uint32_t now_ms) const
	{
		return within(heard_ms, now_ms, GONE_MS);
	}

	bool Panels::Other::isTwice(std::uint32_t now_ms) const
	{
		return within(twice_ms, now_ms, TWICE_MS);
	}

	Panels::Panels(std::size_t ownToUse) :
	  own(ownToUse)
	{
	}

	std::optional<Noticed> Panels::heard(const Frame &answer, std::uint8_t from, std::uint8_t self, std::uint32_t now_ms)
	{
		const std::uint8_t number = number_in(answer, IS_ANSWER);
		if ((0xFF == number) || (number < own))
		{
			return std::nullopt;
		}
		Other &it = others[number - 1];
		if (it.isThere(now_ms) && (from != it.from))
		{
			it.twice_ms = now_ms; // two boards with one number: valves would open that nobody asked for
		}
		it.from = from;
		it.heard_ms = now_ms;
		it.mark = answer[5];
		if ((self != answer[2]) || (it.on != answer[1]) || !marks.isFresh(answer[3], now_ms))
		{
			return std::nullopt;
		}
		if (0 != (answer[4] & 1U))
		{
			it.did_ms = now_ms;
		}
		const std::size_t relay = (answer[4] >> 1) & 7U;
		return Noticed{ RELAYS_OF_ONE * number + relay, 0 != ((it.on >> relay) & 1U), static_cast<Fault>((answer[4] >> 4) & 3U) };
	}

	std::vector<Frame> Panels::orders(std::uint32_t on, std::uint32_t alone, std::uint32_t alone_ms, std::uint32_t now_ms)
	{
		std::vector<Frame> result;
		for (std::size_t i = own - 1; i < others.size(); i++)
		{
			Other &it = others[i];
			const bool isNew = of(on, i) != it.on;
			it.on = of(on, i);
			if (it.isThere(now_ms) && (isNew || !within(it.told_ms, now_ms, REPEAT_MS)))
			{
				it.told_ms = now_ms;
				const std::uint32_t units = std::min<std::uint32_t>((alone_ms + UNIT_MS - 1) / UNIT_MS, 0xFF);
				const std::uint8_t mark = marks.next(now_ms);
				result.push_back(Frame{ static_cast<std::uint8_t>(IS_ORDER + i + 1), it.on, of(alone, i), static_cast<std::uint8_t>(units), mark, it.mark, 'I', 'B' });
			}
		}
		return result;
	}

	void Panels::again()
	{
		for (Other &it : others)
		{
			it.told_ms.reset();
		}
	}

	bool Panels::obey(std::size_t relays, std::uint32_t now_ms) const
	{
		for (std::size_t i = own - 1; (i < others.size()) && (relays > RELAYS_OF_ONE * (i + 1)); i++)
		{
			if (!within(others[i].did_ms, now_ms, PATIENCE_MS) || others[i].isTwice(now_ms))
			{
				return false;
			}
		}
		return true;
	}

	std::size_t Panels::relays(std::uint32_t now_ms) const
	{
		std::size_t groups = own;
		while ((groups <= others.size()) && others[groups - 1].isThere(now_ms) && !others[groups - 1].isTwice(now_ms))
		{
			groups++; // those behind a gap have the wrong number
		}
		return groups * RELAYS_OF_ONE;
	}

	// --- Another one -------------------------------------------------------------------------------

	Panel::Panel(std::uint8_t numberToUse) :
	  number(numberToUse)
	{
	}

	void Panel::heard(const Frame &order, std::uint8_t from, std::uint32_t now_ms)
	{
		if (number != number_in(order, IS_ORDER))
		{
			return;
		}
		if ((NOBODY != head) && (from != head) && (now_ms - heard_ms < PATIENCE_MS))
		{
			return; // another box on the same cable. It hears whom this board obeys
		}
		asked = true;
		if (!marks.isFresh(order[5], now_ms))
		{
			return; // it waited somewhere, and what it wants may be long over
		}
		head = from;
		heard_ms = now_ms;
		on = order[1];
		alone = order[2];
		alone_ms = order[3] * UNIT_MS;
		mark = order[4];
	}

	std::uint8_t Panel::relays(std::uint32_t now_ms)
	{
		if (NOBODY == head)
		{
			return 0;
		}
		const std::uint32_t silent_ms = now_ms - heard_ms;
		if (silent_ms < PATIENCE_MS)
		{
			return on;
		}
		on = 0;
		if (silent_ms < PATIENCE_MS + PAUSE_MS)
		{
			return 0; // a motor must not be turned round without a pause
		}
		if (silent_ms < PATIENCE_MS + PAUSE_MS + alone_ms)
		{
			return alone;
		}
		head = NOBODY;
		return 0;
	}

	std::optional<Frame> Panel::answer(bool obey, const std::array<Fault, RELAYS_OF_ONE> &faults, std::uint32_t now_ms)
	{
		if (!asked && within(said_ms, now_ms, PATIENCE_MS))
		{
			return std::nullopt;
		}
		asked = false;
		said_ms = now_ms;
		// As long as it is alone it stays with one mark, a new one: after hours, too, no order from before has it
		const std::uint8_t its = (isAlone && (NOBODY == head)) ? marks.again(now_ms) : marks.next(now_ms);
		isAlone = NOBODY == head;
		const auto is = static_cast<std::uint8_t>((obey ? 1U : 0U) | (told << 1) | (static_cast<unsigned>(faults[told]) << 4));
		told = (told + 1) % RELAYS_OF_ONE;
		return Frame{ static_cast<std::uint8_t>(IS_ANSWER + number), relays(now_ms), head, mark, is, its, 'I', 'B' };
	}
}
