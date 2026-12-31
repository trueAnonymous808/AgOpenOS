// More valves than one board has relays for: more boards, on the same ISOBUS cable.
#pragma once
#include "faults.hpp"
#include "settings.hpp"

#include <array>
#include <optional>
#include <vector>

namespace box
{
	/// @details The relays are counted in groups of eight, and a box has up to four groups. A board has one of them, our own large one two.
	/// The first board is the box, with the first group. It tells every other group ten times a second which of its relays shall
	/// be on, and that one answers how they stand. Both are messages of our own (Proprietary B of ISO 11783-3), which no other device needs to know:
	///   order    B0h + number, relays on, relays on when the first board falls silent, for how long (0.2 s), mark, mark of the last answer, 'I', 'B'
	///   answer   A0h + number, relays on, address of the board that it obeys, mark of the last order, how it is, mark, 'I', 'B'
	///            how it is: bit 0 whether the relays answer, bits 1 to 3 one of them, the next one every time, bits 4 to 5 what is wrong with its wire
	/// The number is 1 to 3 for the second to the fourth group. Each side believes only what has a mark that it gave out itself a
	/// moment ago: while the cable is out, orders wait in the queues, and an old one would open valves when it is plugged in again.
	using Frame = std::array<std::uint8_t, 8>;
	constexpr std::uint32_t ORDER = 0xFFB0, ANSWER = 0xFFB1; ///< Their parameter groups
	constexpr std::size_t OTHERS = RELAYS / RELAYS_OF_ONE - 1;
	constexpr std::uint32_t REPEAT_MS = 100, PATIENCE_MS = 500, PAUSE_MS = 200;

	/// The marks that one side gave out
	class Marks
	{
	public:
		std::uint8_t next(std::uint32_t now_ms);
		/// The same as the last time
		std::uint8_t again(std::uint32_t now_ms);
		/// @returns whether it was given out no longer ago than the patience
		bool isFresh(std::uint8_t mark, std::uint32_t now_ms) const;

	private:
		std::array<std::optional<std::uint32_t>, 256> given_ms;
		std::uint8_t last = 0;
	};

	/// What a board says of one of its relays
	struct Noticed
	{
		std::size_t relay; ///< Of the box, the first one is 0
		bool on;
		Fault fault;
	};

	/// What the first board knows of the others
	class Panels
	{
	public:
		/// @param[in] own The groups that the first board has itself, 1 or 2
		explicit Panels(std::size_t own = 1);

		/// @param[in] from The address of the one that answered
		/// @param[in] self Ours
		/// @returns what it says of a relay, if it is not long over
		std::optional<Noticed> heard(const Frame &answer, std::uint8_t from, std::uint8_t self, std::uint32_t now_ms);

		/// @param[in] on All relays of the box, the first one is bit 0
		/// @param[in] alone The relays that shut the valves when nothing is heard of us any more, and for how long
		/// @returns what has to be sent now
		std::vector<Frame> orders(std::uint32_t on, std::uint32_t alone, std::uint32_t alone_ms, std::uint32_t now_ms);
		/// What orders() returned was not sent
		void again();

		/// @returns whether the boards that so many relays need are there, and have done what they were told
		bool obey(std::size_t relays, std::uint32_t now_ms) const;
		/// How many relays there are, those of the first board among them
		std::size_t relays(std::uint32_t now_ms) const;

	private:
		struct Other
		{
			std::uint8_t on = 0, from = 0, mark = 0;
			bool isThere(std::uint32_t now_ms) const;
			bool isTwice(std::uint32_t now_ms) const;
			std::optional<std::uint32_t> heard_ms, did_ms, twice_ms, told_ms;
		};
		const std::size_t own;
		std::array<Other, OTHERS> others;
		Marks marks;
	};

	/// What a group on another board does. It has no settings and no page: the first one tells it everything
	class Panel
	{
	public:
		/// @param[in] number 1 to 3
		explicit Panel(std::uint8_t number);

		void heard(const Frame &order, std::uint8_t from, std::uint32_t now_ms);
		/// @returns the relays that shall be on. All are off when the first board falls silent; motors shut their valves before that
		std::uint8_t relays(std::uint32_t now_ms);
		/// @param[in] faults What is wrong with its relays
		/// @returns the answer to every order, and one now and then without any: so the first board finds it
		std::optional<Frame> answer(bool obey, const std::array<Fault, RELAYS_OF_ONE> &faults, std::uint32_t now_ms);

	private:
		const std::uint8_t number;
		std::uint8_t on = 0, alone = 0, head = NOBODY, mark = 0;
		std::uint32_t alone_ms = 0, heard_ms = 0;
		std::optional<std::uint32_t> said_ms;
		std::size_t told = 0; ///< The relay of which it speaks next
		Marks marks;
		bool asked = false, isAlone = false;
		static constexpr std::uint8_t NOBODY = 0xFE;
	};
}
