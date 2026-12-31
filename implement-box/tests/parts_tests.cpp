// The settings, the valves and the boards of a box, without a bus. No library:
//   g++ -std=c++17 -Isrc tests/parts_tests.cpp src/panels.cpp src/settings.cpp src/valves.cpp
#include "panels.hpp"
#include "settings.hpp"
#include "steady.hpp"
#include "valves.hpp"

#include <iostream>
#include <random>

using namespace box;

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
	Panels head;
	std::vector<Panel> others{ Panel(1), Panel(2), Panel(3) };
	std::uint32_t now = 0xFFFFFFFF - 3000; ///< The clock begins again meanwhile
	std::uint32_t on = 0, alone = 0, alone_ms = 0;
	bool plugged[3] = { true, true, true }, answers[3] = { true, true, true };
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
				const auto answer = others[p].answer(answers[p], now);
				if (answer.has_value() && plugged[p] && arrives())
				{
					head.heard(answer.value(), static_cast<std::uint8_t>(0x90 + p), HEAD, now);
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
		CHECK(order[5] == p.answer(true, 990).value()[5]);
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
	p.answer(true, 990);
	p.heard(order, 0x80, 1000);
	Frame none = order;
	none[1] = 0;
	p.heard(none, 0x81, 1100);
	CHECK(0xFF == p.relays(1110));
	const Frame says = p.answer(true, 1110).value();
	CHECK((0xA1 == says[0]) && (0xFF == says[1]) && (0x80 == says[2]) && (1 == says[4]));
	Panels second;
	second.heard(says, 0x90, 0x81, 1110);
	second.orders(0xFF00, 0, 0, 1110);
	second.heard(says, 0x90, 0x81, 1120);
	CHECK(!second.obey(16, 1120)); // it does what somebody else wants
	CHECK(0xFF == p.relays(1490));
	none[5] = p.answer(true, 1495).value()[5];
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

int main()
{
	settings();
	a_contact();
	one_wire();
	motors();
	anything();
	several_boards();
	old_orders();
	alone_with_motors();
	wrong_boards();
	a_bad_cable();
	std::cout << (failed ? "FAILED" : "all right") << std::endl;
	return failed ? 1 : 0;
}
