// The settings and the valves, without a bus. No library: g++ -std=c++17 -Isrc tests/parts_tests.cpp src/settings.cpp src/valves.cpp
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
	CHECK(!s.set(Field::Sections, 0) && !s.set(Field::Sections, 9) && (4 == s.sections()));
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

	CHECK((8 == s.relays()) && s.possible());
	CHECK(s.set(Field::MainValve, 1) && (9 == s.relays()) && !s.possible());
	CHECK(!Settings::read(s.write()).has_value()); // more relays than there are
	CHECK((8 == with({ { Field::Sections, 4 }, { Field::Motor, 1 } }).relays()));
	CHECK(!with({ { Field::Sections, 5 }, { Field::Motor, 1 } }).possible());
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

int main()
{
	settings();
	a_contact();
	one_wire();
	motors();
	anything();
	std::cout << (failed ? "FAILED" : "all right") << std::endl;
	return failed ? 1 : 0;
}
