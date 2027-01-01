// The settings, the valves and the boards of a box, without a bus. No library:
//   g++ -std=c++17 -Isrc tests/parts_tests.cpp src/panels.cpp src/settings.cpp src/switches.cpp src/valves.cpp
#include "beats.hpp"
#include "chain.hpp"
#include "panels.hpp"
#include "settings.hpp"
#include "steady.hpp"
#include "switches.hpp"
#include "valves.hpp"

#include <algorithm>
#include <iostream>
#include <random>

using namespace box;

static const std::array<Fault, RELAYS_OF_ONE> FINE{};

static int failed = 0;
#define CHECK(what) \
	do \
	{ \
		if (!(what)) \
		{ \
			failed++; \
			std::cout << __FILE__ << ":" << __LINE__ << ": " << #what << std::endl; \
		} \
	} while (false)

static Settings with(std::initializer_list<std::pair<Field, int>> values)
{
	Settings s;
	for (const auto &v : values)
	{
		CHECK(s.set(v.first, v.second));
	}
	return s;
}

static void settings()
{
	Settings s;
	CHECK(s.possible());
	CHECK(4 == s.sections());
	CHECK(!s.set(Field::Sections, 0) && !s.set(Field::Sections, 17) && (4 == s.sections()));
	CHECK(!s.set(Field::Sections, 4294967300LL) && (4 == s.sections())); // 4 in its low half
	CHECK(s.set(Field::Behind, -500) && !s.set(Field::Behind, -501));

	CHECK(s.set(Field::Width8, 125) && s.set(Field::Sections, 8));
	const std::string kept = s.write();
	CHECK(Settings::read(kept).has_value() && (Settings::read(kept).value() == s));

	// Not whole: nothing of it is used
	CHECK(!Settings::read("").has_value());
	for (std::size_t n = 0; n < kept.size(); n++)
	{
		CHECK(!Settings::read(kept.substr(0, n)).has_value());
		for (int bit = 0; bit < 8; bit++)
		{
			std::string wrong = kept;
			wrong[n] = static_cast<char>(wrong[n] ^ (1 << bit));
			CHECK(!Settings::read(wrong).has_value());
		}
	}

	CHECK((8 == s.relays()) && s.possible(8));
	CHECK(s.set(Field::MainValve, 1) && (9 == s.relays()) && !s.possible(8) && s.possible(16));
	CHECK((8 == with({ { Field::Sections, 4 }, { Field::Motor, 1 } }).relays()));
	const Settings most = with({ { Field::Sections, 16 }, { Field::Motor, 1 } });
	CHECK((32 == most.relays()) && most.possible() && !most.possible(24) && Settings::read(most.write()).has_value());
	const Settings tooMuch = with({ { Field::Sections, 16 }, { Field::Motor, 1 }, { Field::MainValve, 1 } });
	CHECK((33 == tooMuch.relays()) && !tooMuch.possible());
	CHECK(!Settings::read(tooMuch.write()).has_value()); // more relays than a box can have
}

static void one_wire()
{
	Valves v(with({ { Field::Sections, 3 }, { Field::MainValve, 1 } }));
	CHECK(0 == v.update({ false, false, false }, 0.02));
	CHECK(0b1101 == v.update({ true, false, true }, 0.02)); // and the main valve
	CHECK(0 == v.shut());
	CHECK(0 == v.update({}, 0.02)); // fewer than it has: shut
	CHECK(!v.moving());
}

static void motors()
{
	Valves v(with({ { Field::Sections, 2 }, { Field::Motor, 1 }, { Field::Travel, 10 }, { Field::MainValve, 1 } }));
	const std::vector<bool> none = { false, false }, first = { true, false };
	const auto run = [&v](const std::vector<bool> &open, double seconds) {
		std::uint32_t on = 0;
		for (int i = 0; i < static_cast<int>(seconds / 0.02 + 0.5); i++)
		{
			on = v.update(open, 0.02);
		}
		return on;
	};
	CHECK(0 == run(none, 0.1)); // a pause first
	CHECK(0b1010 == run(none, 0.2)); // where they stood nobody knows: both shut
	CHECK(v.moving());
	CHECK(0 == run(none, 1.2) && !v.moving()); // the motors do not run for ever
	CHECK(0b10000 == run(first, 0.1)); // the main valve; the motor waits
	CHECK(0b10001 == run(first, 0.5));
	CHECK(0 == run(none, 0.1)); // turned round halfway: off first
	CHECK(0b0010 == run(none, 0.9)); // and then all the way, though it was only half open
	CHECK(0 == run(none, 1.0));

	run(first, 0.5);
	CHECK(0 == v.shut()); // at once
	CHECK(0 == v.update(none, 0.02)); // no turning round without a pause
	CHECK((run(none, 0.3) & 0b10) != 0);
	CHECK(0 == run(none, 1.2) && !v.moving());
	CHECK((0b1010 == v.alone()) && (1000 == v.alone_ms())); // the main valve is none of them: it shuts without a relay

	Valves all(with({ { Field::Sections, 16 }, { Field::Motor, 1 } }));
	CHECK(0xAAAAAAAA == all.alone());
	for (int i = 0; i < 60; i++)
	{
		all.update(std::vector<bool>(16, false), 0.1);
	}
	all.update(std::vector<bool>(16, true), 0.1);
	all.update(std::vector<bool>(16, true), 0.2);
	CHECK(0x55555555 == all.update(std::vector<bool>(16, true), 0.1));
	Valves single(with({ { Field::Sections, 16 }, { Field::MainValve, 1 } }));
	CHECK((0x1FFFF == single.update(std::vector<bool>(16, true), 0.1)) && (0 == single.alone()) && (0 == single.alone_ms()));
}

/// Whatever is wanted, and however late the calls are: never both ways of one motor, never turned round without a pause, and in
/// the end every valve stands as it was wanted last.
static void anything()
{
	std::mt19937 random(1);
	const Settings s = with({ { Field::Sections, 3 }, { Field::Motor, 1 }, { Field::Travel, 20 } });
	for (int trial = 0; trial < 300; trial++)
	{
		Valves v(s);
		std::vector<bool> open(3);
		double place[3] = { (random() % 101) / 50.0, (random() % 101) / 50.0, (random() % 101) / 50.0 }; // s from shut
		double off[3] = { 9, 9, 9 };
		int way[3] = { 0, 0, 0 };
		for (int step = 0; step < 900; step++)
		{
			const double passed = 0.01 + (random() % 5) / 100.0;
			if ((step < 600) && (0 == random() % 40))
			{
				open[random() % 3] = 0 != random() % 2;
			}
			const bool shut = (step < 600) && (0 == random() % 150);
			if (shut)
			{
				open = { false, false, false };
			}
			const std::uint32_t on = shut ? v.shut() : v.update(open, passed);
			for (int i = 0; i < 3; i++)
			{
				const int now = ((on >> (2 * i)) & 1U) ? 1 : (((on >> (2 * i + 1)) & 1U) ? -1 : 0);
				CHECK(3U != ((on >> (2 * i)) & 3U));
				CHECK((0 == now) || (0 == way[i]) || (now == way[i]) || (off[i] >= 0.1));
				off[i] = (0 == now) ? off[i] + passed : 0;
				way[i] = (0 == now) ? way[i] : now;
				place[i] = std::min(2.0, std::max(0.0, place[i] + now * passed));
			}
		}
		for (int i = 0; i < 3; i++)
		{
			CHECK(open[i] ? (place[i] > 1.9) : (place[i] < 0.1));
		}
	}
}

static void a_contact()
{
	Steady contact(50);
	std::uint32_t now = 0xFFFFFFFF - 200; // its clock begins again meanwhile
	const auto stays = [&](bool closed, int ms) {
		bool state = false;
		for (int i = 0; i < ms; i += 10, now += 10)
		{
			state = contact.update(closed, now);
		}
		return state;
	};
	CHECK(!stays(false, 100));
	CHECK(!stays(true, 40) && !stays(false, 10) && !stays(true, 40)); // it bounces
	CHECK(stays(true, 30));
	CHECK(stays(false, 40) && stays(true, 10) && stays(false, 50) && !stays(false, 10));
	CHECK(!stays(false, 300) && stays(true, 60));
}

/// A box of four boards on a cable that loses what it is told to
struct Cable
{
	static constexpr std::uint8_t HEAD = 0x80;
	explicit Cable(std::size_t own = 1) :
	  head(own)
	{
	}
	Panels head;
	std::vector<Panel> others{ Panel(1), Panel(2), Panel(3) };
	std::uint32_t now = 0xFFFFFFFF - 3000; ///< The clock begins again meanwhile
	std::uint32_t on = 0, alone = 0, alone_ms = 0;
	bool plugged[3] = { true, true, true }, answers[3] = { true, true, true };
	std::array<Fault, RELAYS_OF_ONE> faults[3]{};
	std::vector<Noticed> noticed;
	unsigned lost_percent = 0;
	bool keeps = false; ///< What the head says while a board is pulled off waits in a queue, and comes when it is there again
	std::vector<Frame> waiting[3];
	std::mt19937 random{ 7 };

	bool arrives() { return random() % 100 >= lost_percent; }

	/// @returns the relays of all boards after so many ms
	std::uint32_t run(int ms)
	{
		std::uint32_t are = 0;
		for (int i = 0; i < ms; i += 10, now += 10)
		{
			for (std::size_t p = 0; p < 3; p++)
			{
				if (plugged[p] && !waiting[p].empty())
				{
					others[p].heard(waiting[p].front(), HEAD, now);
					waiting[p].erase(waiting[p].begin());
				}
			}
			for (const Frame &order : head.orders(on, alone, alone_ms, now))
			{
				for (std::size_t p = 0; p < 3; p++)
				{
					if (keeps && !plugged[p])
					{
						waiting[p].push_back(order);
					}
					if (plugged[p] && arrives())
					{
						others[p].heard(order, HEAD, now);
					}
				}
			}
			are = on & 0xFF;
			for (std::size_t p = 0; p < 3; p++)
			{
				const std::uint32_t its = others[p].relays(now);
				are |= its << (8 * (p + 1));
				const auto answer = others[p].answer(answers[p], faults[p], now);
				if (answer.has_value() && plugged[p] && arrives())
				{
					if (const auto it = head.heard(answer.value(), static_cast<std::uint8_t>(0x90 + p), HEAD, now))
					{
						noticed.push_back(it.value());
					}
				}
			}
		}
		return are;
	}
};

static void several_boards()
{
	Cable c;
	CHECK((8 == c.head.relays(c.now)) && c.head.obey(8, c.now) && !c.head.obey(9, c.now));
	c.run(600);
	CHECK((32 == c.head.relays(c.now)) && c.head.obey(32, c.now)); // they are found by themselves
	c.on = 0x81420F3C;
	CHECK(0x81420F3C == c.run(20)); // at once, not with the next beat
	CHECK((0x81420F3C == c.run(5000)) && c.head.obey(32, c.now));
	c.on = 0;
	CHECK(0 == c.run(10));

	// One is pulled off: what it holds open shuts by itself, and the box knows it
	c.on = 0xFFFFFFFF;
	c.run(300);
	c.plugged[1] = false;
	CHECK(0xFFFFFFFF == c.run(300));
	CHECK((0xFF00FFFF == c.run(300)) && !c.head.obey(17, c.now) && c.head.obey(16, c.now));
	c.run(1500);
	CHECK(16 == c.head.relays(c.now)); // the one behind the gap has the wrong number
	c.on = 0;
	c.plugged[1] = true;
	CHECK((0 == c.run(700)) && c.head.obey(32, c.now) && (32 == c.head.relays(c.now)));

	// Its relays do not answer
	c.answers[2] = false;
	c.run(600);
	CHECK(!c.head.obey(25, c.now) && c.head.obey(24, c.now));
	c.answers[2] = true;
	c.run(200);
	CHECK(c.head.obey(25, c.now));
}

/// The cable is pulled out while all is open, and plugged in again: what was said before must not open anything
static void old_orders()
{
	for (const int out_ms : { 700, 1400, 5000, 127000, 128000, 129000, 256000 }) // the marks begin anew after a while
	{
		Cable c;
		c.keeps = true;
		c.run(600);
		c.on = 0xFFFFFFFF;
		CHECK(0xFFFFFFFF == c.run(300));
		for (bool &p : c.plugged)
		{
			p = false;
		}
		c.run(400);
		c.on = 0; // the head has noticed it, too
		CHECK((0 == c.run(out_ms - 400)) && !c.waiting[0].empty());
		for (bool &p : c.plugged)
		{
			p = true;
		}
		for (int i = 0; i < 300; i++)
		{
			CHECK(0 == c.run(10));
		}
		CHECK(c.waiting[0].empty() && c.head.obey(32, c.now));
		c.on = 0xFFFFFFFF;
		CHECK(0xFFFFFFFF == c.run(20));
	}
}

static void alone_with_motors()
{
	Cable c;
	c.alone = 0xAAAAAAAA;
	c.alone_ms = 3000;
	c.run(600);
	c.on = 0x55555555;
	c.run(300);
	for (bool &p : c.plugged)
	{
		p = false;
	}
	c.run(450);
	c.on = 0;
	CHECK(0 == c.run(100)); // a pause, before the motors are turned round
	CHECK(0xAAAAAA00 == c.run(200));
	CHECK(0xAAAAAA00 == c.run(2800));
	CHECK(0 == c.run(300)); // and not for ever
	CHECK(0 == c.run(9000));
}

static void wrong_boards()
{
	const Frame order = { 0xB1, 0xFF, 0, 0, 1, 1, 'I', 'B' };
	const auto after = [&order](std::size_t place, std::uint8_t value) {
		Panel p(1);
		CHECK(order[5] == p.answer(true, FINE, 990).value()[5]);
		Frame f = order;
		f[place] = value;
		p.heard(f, 0x80, 1000);
		return p.relays(1010);
	};
	CHECK(0xFF == after(4, 1));
	CHECK((0 == after(0, 0xB2)) && (0 == after(0, 0xA1)) && (0 == after(0, 0xB0)) && (0 == after(6, 'X')) && (0 == after(7, 0xFF))); // not for it, or none of ours
	CHECK((0 == after(5, 0)) && (0 == after(5, 2))); // marks that it did not give out

	// Two boxes on one cable: it obeys the one that it heard first, until that is gone
	Panel p(1);
	p.answer(true, FINE, 990);
	p.heard(order, 0x80, 1000);
	Frame none = order;
	none[1] = 0;
	p.heard(none, 0x81, 1100);
	CHECK(0xFF == p.relays(1110));
	const Frame says = p.answer(true, FINE, 1110).value();
	CHECK((0xA1 == says[0]) && (0xFF == says[1]) && (0x80 == says[2]) && (3 == says[4])); // the relays answer, and it speaks of the second one;
	Panels second;
	second.heard(says, 0x90, 0x81, 1110);
	second.orders(0xFF00, 0, 0, 1110);
	second.heard(says, 0x90, 0x81, 1120);
	CHECK(!second.obey(16, 1120)); // it does what somebody else wants
	CHECK(0xFF == p.relays(1490));
	none[5] = says[5]; // given out at 1110
	none[1] = 0x0F;
	p.heard(none, 0x81, 1600);
	CHECK(0x0F == p.relays(1610));

	// Two boards with the same bridges
	Panels head;
	Frame a = { 0xA1, 0, 0x80, 0, 1, 7, 'I', 'B' };
	head.heard(a, 0x90, 0x80, 990);
	const std::vector<Frame> first = head.orders(0, 0, 0, 995);
	CHECK((1 == first.size()) && (7 == first[0][5]) && !head.obey(16, 995));
	a[3] = first[0][4];
	head.heard(a, 0x90, 0x80, 1000);
	CHECK(head.obey(16, 1010) && (16 == head.relays(1010)));
	head.heard(a, 0x91, 0x80, 1100);
	CHECK(!head.obey(16, 1110) && (8 == head.relays(1110)) && head.obey(8, 1110));
}

/// Whatever is lost on the cable: no relay is on for longer than the patience after it was last wanted, and a cable that loses a
/// little does not stop the work.
static void a_bad_cable()
{
	Cable c;
	c.lost_percent = 30;
	c.run(3000);
	std::uint32_t wanted_ms[32] = {};
	bool ever[32] = {};
	int refused = 0;
	for (int step = 0; step < 60000; step++)
	{
		if (0 == c.random() % 50)
		{
			c.on ^= 1U << (c.random() % 32);
		}
		for (int i = 0; i < 32; i++)
		{
			if ((c.on >> i) & 1U)
			{
				wanted_ms[i] = c.now;
				ever[i] = true;
			}
		}
		const std::uint32_t are = c.run(10);
		refused += c.head.obey(32, c.now) ? 0 : 1;
		for (int i = 0; i < 32; i++)
		{
			CHECK((0 == ((are >> i) & 1U)) || (ever[i] && (c.now - wanted_ms[i] <= PATIENCE_MS + 20)));
		}
	}
	CHECK(refused > 0); // half of all rounds fail: it does notice that
	c.lost_percent = 2;
	c.run(3000);
	refused = 0;
	for (int step = 0; step < 60000; step++)
	{
		c.run(10);
		refused += c.head.obey(32, c.now) ? 0 : 1;
	}
	CHECK(0 == refused);
}

/// What a board says of its wires reaches the box, for every relay, with whether it was on
static void their_wires()
{
	Cable c;
	c.run(600);
	c.on = 1U << 20;
	c.run(200);
	c.noticed.clear();
	c.faults[1][4] = Fault::NoCurrent; // relay 20
	c.faults[2][7] = Fault::StaysOn; // relay 31
	c.run(1700); // all eight in turn, ten times a second
	const auto says = [&c](std::size_t relay, bool on, Fault fault) {
		return std::any_of(c.noticed.begin(), c.noticed.end(), [&](const Noticed &n) { return (relay == n.relay) && (on == n.on) && (fault == n.fault); });
	};
	CHECK(says(20, true, Fault::NoCurrent) && says(31, false, Fault::StaysOn) && says(19, false, Fault::None));
	CHECK(!says(20, true, Fault::None) && !says(28, false, Fault::StaysOn) && !says(12, false, Fault::NoCurrent));

	Faults f;
	CHECK(!f.notice(3, true, Fault::None) && f.notice(3, true, Fault::NoCurrent) && (Fault::NoCurrent == f.of(3)));
	CHECK(!f.notice(3, false, Fault::None) && (Fault::NoCurrent == f.of(3))); // it is off because of that: why must be read
	CHECK(!f.notice(3, true, Fault::None) && (Fault::None == f.of(3))); // tried again, and it works
	CHECK(!f.notice(5, false, Fault::StaysOn) && (Fault::StaysOn == f.of(5)) && !f.notice(5, false, Fault::None) && (Fault::None == f.of(5)));
	CHECK(!f.notice(RELAYS, true, Fault::Short) && (Fault::None == f.of(RELAYS)));

	Valves plain(with({ { Field::Sections, 3 }, { Field::MainValve, 1 } })), motor(with({ { Field::Sections, 3 }, { Field::Motor, 1 }, { Field::MainValve, 1 } }));
	using Range = std::pair<std::size_t, std::size_t>;
	CHECK((Range{ 1, 2 } == plain.sections(1)) && (Range{ 0, 3 } == plain.sections(3)) && (Range{ 1, 2 } == motor.sections(3)) && (Range{ 0, 3 } == motor.sections(6)));
	CHECK(!plain.rests(1) && motor.rests(5) && !motor.rests(6)); // the main valve has no motor
	const Range nobody = plain.sections(4);
	CHECK(nobody.first >= nobody.second);
}

/// The first board has 16 outputs: the third group is the first on another board
static void two_groups()
{
	Cable c(2);
	c.plugged[0] = false; // nobody has that number
	CHECK((16 == c.head.relays(c.now)) && c.head.obey(16, c.now) && !c.head.obey(17, c.now));
	c.run(600);
	CHECK((32 == c.head.relays(c.now)) && c.head.obey(32, c.now));
	c.on = 0x5AC30000;
	c.faults[0].fill(Fault::Short);
	CHECK(0x5AC30000 == (c.run(300) & 0xFFFF0000));
	CHECK(std::none_of(c.noticed.begin(), c.noticed.end(), [](const Noticed &n) { return n.relay < 16; }));

	Panels head(2); // a board that has the number of the second group all the same is not listened to
	const Frame a = { 0xA1, 0, 0x80, 0, 1, 7, 'I', 'B' };
	CHECK(!head.heard(a, 0x90, 0x80, 990).has_value() && head.orders(0xFFFF, 0, 0, 995).empty() && (16 == head.relays(995)));
	CHECK((32 == Panels(4).relays(5)) && Panels(4).obey(32, 5) && Panels(4).orders(~0U, 0, 0, 5).empty());
}

/// The electronics of our own board (../board): five registers, and behind them for every output a switch to 12 V and one to ground
struct Registers
{
	std::uint64_t inside = 0, shown = 0;
	bool in = false, was = false, latched = false;
	int broken = -1; ///< This one of them is dead: nothing comes through
	int spark = -1; ///< After so many steps one bit turns over
	void data(bool high) { in = high; }
	void clock(bool high)
	{
		if (high && !was)
		{
			inside = ((inside << 1) | (in ? 1U : 0U)) & 0xFFFFFFFFFFULL;
			if (broken >= 0)
			{
				inside &= ~(std::uint64_t{ 0xFF } << (8 * broken));
			}
			inside ^= (0 == spark--) ? 0x400 : 0;
		}
		was = high;
	}
	void latch(bool high)
	{
		shown = (high && !latched) ? inside : shown;
		latched = high;
	}
	bool back() const { return 0 != ((inside >> 39) & 1U); }
};

static void a_chain()
{
	Registers r;
	Chain<Registers> chain(r);
	std::mt19937_64 random(3);
	for (int i = 0; i < 200; i++)
	{
		const std::uint64_t word = random() & 0xFFFFFFFFFFULL;
		CHECK(chain.show(word, 40) && (word == r.shown));
	}
	for (int step = 0; step < 80; step++)
	{
		const std::uint64_t word = random() & 0xFFFFFFFFFFULL;
		r.spark = step;
		CHECK(chain.show(word, 40)); // sent again
		CHECK((step >= 40) || (word == r.shown));
		CHECK(chain.show(word, 40) && (word == r.shown)); // what is sent last nobody can read before it is shown: the next time puts it right
	}
	const std::uint64_t before = r.shown;
	for (int dead = 0; dead < 5; dead++)
	{
		r.broken = dead;
		CHECK(!chain.show(0xFFFFFFFFFFULL, 40) && (before == r.shown)); // it stays as it was
	}
	r.broken = -1;
	CHECK(chain.show(0, 40) && (0 == r.shown));
}

/// The board with valves on it, and what can happen to their wires
struct Yard
{
	explicit Yard(std::size_t outputs) :
	  switches(outputs), many(outputs)
	{
	}
	Switches switches;
	const std::size_t many;
	Fault wires[16] = {};
	std::uint32_t now = 0xFFFFFFFF - 1000;
	std::uint64_t word = 0;

	bool high(std::size_t i) const { return 0 != ((word >> Switches::WIRES.high[i]) & 1U); }
	bool low(std::size_t i) const { return 0 != ((word >> Switches::WIRES.low[i]) & 1U); }

	void run(std::uint16_t on, int ms)
	{
		for (int t = 0; t < ms; t += 10, now += 10)
		{
			const bool second = switches.second();
			const std::uint64_t before = word;
			word = switches.registers(on, now);
			std::size_t asked = 16;
			for (std::size_t s = 0; s < 8; s++)
			{
				if ((word >> Switches::WIRES.ask[s]) & 1U)
				{
					CHECK(16 == asked); // only one at a time speaks on the common wire
					// The lower four switches are turned on the board: there the first channel is the output with the higher number
					asked = 2 * s + ((second != (s >= 4)) ? 1 : 0);
				}
			}
			CHECK(asked < many);
			for (std::size_t i = 0; i < 16; i++)
			{
				CHECK(!(high(i) && low(i))); // that would be a short circuit through both switches
				CHECK(!(high(i) && ((before >> Switches::WIRES.low[i]) & 1U)) && !(low(i) && ((before >> Switches::WIRES.high[i]) & 1U))); // nor from one to the other
				CHECK((i < many) || (!high(i) && !low(i)));
			}
			std::uint32_t mA = 0;
			if (high(asked))
			{
				mA = (Fault::NoCurrent == wires[asked]) ? 2 : ((Fault::Short == wires[asked]) ? 8000 : 700);
			}
			else if (Fault::StaysOn == wires[asked])
			{
				mA = 3500;
			}
			switches.measured(mA, now + 2);
		}
	}
};

static void transistors()
{
	// Every one of the 40 outputs of the registers has one thing to do
	std::vector<int> used(Switches::BITS);
	for (std::size_t i = 0; i < 16; i++)
	{
		used[Switches::WIRES.high[i]]++;
		used[Switches::WIRES.low[i]]++;
		used[Switches::WIRES.ask[i / 2]] += (0 == i % 2) ? 1 : 0;
	}
	CHECK(std::all_of(used.begin(), used.end(), [](int n) { return 1 == n; }));

	Yard y(16);
	y.run(0b0000000000100001, 30); // 1 and 6
	CHECK(y.high(0) && !y.low(0) && y.low(1) && !y.high(1) && y.high(5) && y.low(4) && !y.high(2) && !y.low(2)); // a motor from 1 to 2 runs
	y.run(0b0000000000000010, 30);
	CHECK(y.high(1) && y.low(0) && !y.high(5) && !y.low(4)); // and now the other way
	y.run(0b0000000000000011, 30);
	CHECK(y.high(1) && y.high(0) && !y.low(0) && !y.low(1)); // two plain valves
	y.run(0, 10);
	for (std::size_t i = 0; i < 16; i++)
	{
		CHECK(!y.high(i) && !y.low(i)); // off at once
	}
	std::mt19937 random(5);
	for (int i = 0; i < 3000; i++)
	{
		y.run(static_cast<std::uint16_t>(random()), 10 * (1 + random() % 3)); // whatever comes: the checks are in run()
	}

	for (const std::size_t many : { std::size_t{ 8 }, std::size_t{ 16 } })
	{
		Yard f(many);
		const std::uint16_t all = static_cast<std::uint16_t>((1U << many) - 1U);
		f.run(all, 2000);
		for (std::size_t i = 0; i < many; i++)
		{
			CHECK(Fault::None == f.switches.fault(i));
		}
		f.wires[2] = Fault::NoCurrent;
		f.wires[many - 1] = Fault::Short;
		f.run(all, 1000);
		CHECK((Fault::NoCurrent == f.switches.fault(2)) && (Fault::Short == f.switches.fault(many - 1)) && (Fault::None == f.switches.fault(3)));
		f.run(static_cast<std::uint16_t>(all & ~4U), 20);
		CHECK(Fault::None == f.switches.fault(2)); // switched off: what was measured is over
		f.wires[2] = Fault::StaysOn;
		f.run(static_cast<std::uint16_t>(all & ~4U), 1000);
		CHECK(Fault::StaysOn == f.switches.fault(2));
		f.wires[2] = Fault::None;
		f.wires[many - 1] = Fault::None;
		f.run(all, 1000);
		CHECK((Fault::None == f.switches.fault(2)) && (Fault::None == f.switches.fault(many - 1)) && (Fault::None == f.switches.fault(16)));
	}

	// Only one of two partners is on: what it draws is its own, on every switch
	for (std::size_t i = 0; i < 16; i++)
	{
		Yard one(16);
		one.run(static_cast<std::uint16_t>(1U << i), 1000);
		for (std::size_t o = 0; o < 16; o++)
		{
			CHECK(Fault::None == one.switches.fault(o));
		}
		one.wires[i] = Fault::NoCurrent;
		one.run(static_cast<std::uint16_t>(1U << i), 1000);
		CHECK((Fault::NoCurrent == one.switches.fault(i)) && (Fault::None == one.switches.fault(i ^ 1U)));
	}

	// The current of a coil comes slowly, and one odd number is no fault
	Switches slow(8);
	std::uint32_t t = 5000;
	for (int i = 0; i < 400; i++, t += 10)
	{
		slow.registers(0xFF, t);
		slow.measured((t < 5190) ? 0 : ((0 == i % 24) ? 0 : 900), t);
		for (std::size_t o = 0; o < 8; o++)
		{
			CHECK(Fault::None == slow.fault(o));
		}
	}
}

static void impulses()
{
	std::mt19937 dice(7);
	const auto any = [&dice](int from, int to) { return static_cast<std::uint32_t>(std::uniform_int_distribution<int>(from, to)(dice)); };
	for (int i = 0; i < 300; i++)
	{
		Beats wire;
		CHECK(0 == wire.impulses().count);
		std::uint32_t us = 0xFFFF0000U + any(0, 60000), fell = 0; // over the end of the clock
		const std::uint32_t least = any(0, 1) ? 70 : 400;
		for (std::uint32_t n = 1; n <= 200; n++)
		{
			const std::uint32_t high = any(static_cast<int>(least) + 130, 20000), low = any(static_cast<int>(least) + 130, 20000);
			us += high;
			fell = us;
			wire.step(false, us);
			for (std::uint32_t k = any(0, 6); k > 0; k--) // the wire swings where it goes down ...
			{
				us += any(0, 9);
				wire.step(0 == k % 2, us); // ... and some steps cannot be told apart. The last one leaves it low
			}
			CHECK((n == wire.impulses().count) && (fell == wire.impulses().last_us));
			us += low;
			wire.step(false, us);
			for (std::uint32_t k = any(0, 6); k > 0; k--)
			{
				wire.step(1 == k % 2, us);
				us += any(1, 9);
			}
			wire.step(true, us);
			CHECK((n == wire.impulses().count) && (fell == wire.impulses().last_us));
		}
	}

	Beats fast; // as many as it can tell apart
	for (std::uint32_t n = 1; n <= 2000; n++)
	{
		fast.step(false, 500 * n);
		fast.step(true, 500 * n + 250);
	}
	CHECK(2000 == fast.impulses().count);
	Beats radio; // what a wire beside it throws in, all 30 us
	for (std::uint32_t n = 1; n <= 2000; n++)
	{
		radio.step(1 == n % 2, 30 * n);
	}
	CHECK(radio.impulses().count <= 1);
}

int main()
{
	settings();
	impulses();
	a_contact();
	one_wire();
	motors();
	anything();
	several_boards();
	old_orders();
	alone_with_motors();
	wrong_boards();
	a_bad_cable();
	their_wires();
	two_groups();
	a_chain();
	transistors();
	std::cout << (failed ? "FAILED" : "all right") << std::endl;
	return failed ? 1 : 0;
}
