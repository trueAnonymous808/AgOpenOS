// The kilograms for a hectare, held on made-up seeders and spreaders. No library:
//   g++ -std=c++17 -Isrc tests/grains_tests.cpp src/grains.cpp src/shaft.cpp src/turning.cpp src/dose.cpp src/settings.cpp
#include "grains.hpp"

#include <algorithm>
#include <cmath>
#include <functional>
#include <iostream>
#include <random>

using namespace box;
using State = Grains::State;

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

static Settings with(Holds holds, std::initializer_list<std::pair<Field, int>> values)
{
	Settings s;
	CHECK(s.set(Field::Regulator, static_cast<int>(holds)));
	for (const auto &v : values)
	{
		CHECK(s.set(v.first, v.second));
	}
	return s;
}

/// What hangs on the box: a motor with a shaft, or a gate
struct Machine
{
	bool gated = false;
	// The motor turns the faster the stronger it is driven, but not at all before a part of it
	double strongest_rpm = 140, begins = 0.1, motor_s = 0.3, turn_kg = 0.5;
	int impulses = 20;
	double uneven = 0; ///< How much the distance between two impulses differs on the shaft
	bool stuck = false, torn = false;
	double rpm = 0, turned = 0, clock_s = 4294.9; ///< Its clock in microseconds soon runs over
	Impulses felt{ 4294967290U, 0 };
	// The gate
	double travel_s = 8, gate = 0.1, leaves = 0, power = 1.4, full_kg_min = 400, play_s = 0.05;
	double shut_v = 0.5, open_v = 4.5, trembling = 0;
	bool crossed = false, dead = false, no_sensor = false, loose = false;
	int last = 0;
	double slack_s = 0;
	// The sections
	int sections = 4, open = 0;
	bool shares = false;
	bool shutters = true; ///< Without them only the gate shuts it
	double kg = 0; ///< That came out of it
	std::mt19937 random{ 7 };

	double flow() const
	{
		return full_kg_min * std::pow(std::max(0.0, gate - leaves) / (1 - leaves), power);
	}

	void step(const Grains::Orders &orders, double dt)
	{
		const double to = stuck ? 0 : strongest_rpm * std::max(0.0, orders.shaft - begins) / (1 - begins);
		rpm = stuck ? 0 : rpm + (to - rpm) * std::min(1.0, dt / motor_s);
		const double before = turned * impulses, after = before + rpm / 60 * dt * impulses;
		for (double i = std::floor(before) + 1; i <= after; i++)
		{
			if (!torn)
			{
				const double wrong = uneven * std::sin(2 * 3.14159265 * i / impulses);
				felt.count++;
				felt.last_us = static_cast<std::uint32_t>(std::fmod((clock_s + dt * std::clamp((i + wrong - before) / (after - before), 0.0, 1.0)) * 1e6, 4294967296.0));
			}
		}
		turned = after / impulses;
		clock_s += dt;

		int way = crossed ? -orders.gate : orders.gate;
		if ((0 != way) && (way != last))
		{
			slack_s = play_s;
			last = way;
		}
		const double moves = dead ? 0 : std::max(0.0, dt - slack_s);
		slack_s = std::max(0.0, slack_s - dt);
		gate = std::clamp(gate + ((0 != way) ? way * moves / travel_s : 0.0), 0.0, 1.0);

		const double part = shutters ? static_cast<double>(open) / sections : 1.0;
		// What a shut section does not get goes to the others, or stays where it is
		kg += (gated ? flow() : rpm * turn_kg) / 60 * dt * (shares ? ((part > 0) ? 1.0 : 0.0) : part);
	}

	Grains::Felt feels()
	{
		const double v = shut_v + gate * (open_v - shut_v) + std::normal_distribution<double>(0, 1)(random) * trembling;
		const double lifted = 5 * 200.0 / (200.0 + 10 * (1 - std::clamp(v, 0.0, 5.0) / 5)); // the board's 200 kilohm are all that still goes to ground
		return { felt, no_sensor ? 0.0f : static_cast<float>(loose ? lifted : std::clamp(v, 0.0, 5.0)) };
	}
};

struct Run
{
	Machine it;
	Settings settings;
	Grains grains{ settings };
	double kmh = 8, t = 0;
	bool works = true;
	int open = 4;
	double ha = 0, most_rpm = 0;
	Grains::Orders last;
	std::function<void(Run &)> each = [](Run &) {};

	Run(const Machine &machine, const Settings &its) :
	  it(machine),
	  settings(its)
	{
		it.sections = static_cast<int>(settings.sections());
		it.open = open = it.sections;
	}

	std::vector<bool> sections() const
	{
		std::vector<bool> those(settings.sections(), false);
		std::fill(those.begin(), those.begin() + (works ? open : 0), true);
		return those;
	}

	void go(double seconds, double dt = 0.02)
	{
		for (const double end = t + seconds; t < end; t += dt)
		{
			each(*this);
			last = grains.update(static_cast<float>(kmh), sections(), it.feels(), dt);
			step(dt);
			ha += works ? kmh / 3.6 * dt * 3 * open / 10000 : 0; // a section has 3 m
		}
	}

	/// @returns how long it took
	double weigh(double most_s = 300, double dt = 0.02)
	{
		const double began = t, before = it.kg;
		works = false;
		for (grains.begin_weighing(); grains.weighing() && (t < began + most_s); t += dt)
		{
			last = grains.weigh(it.feels(), dt);
			it.open = last.open ? it.sections : 0;
			step(dt);
		}
		CHECK((0 == last.shaft) && !grains.weighing());
		const double took = t - began;
		go(2);
		bucket = it.kg - before;
		works = true;
		return took;
	}

	double bucket = 0;

	void step(double dt)
	{
		CHECK((last.shaft >= 0) && (last.shaft <= 1) && (last.gate >= -1) && (last.gate <= 1));
		if (!grains.weighing())
		{
			it.open = works ? open : 0;
		}
		it.step(last, dt);
		most_rpm = std::max(most_rpm, it.rpm);
	}

	/// How far from the wanted amount that is which fell on the field in this time
	double off(double seconds)
	{
		const double kg = it.kg, before = ha;
		go(seconds);
		return (it.kg - kg) / (ha - before) / (settings[Field::Amount] / 10.0) - 1;
	}
};

// 150 kg/ha, 12 m, 8 km/h: 24 kg a minute, 48 turns of half a kilogram
static Settings seeder(std::initializer_list<std::pair<Field, int>> values = {})
{
	Settings s = with(Holds::Shaft, { { Field::TurnGives, 5000 } });
	for (const auto &v : values)
	{
		CHECK(s.set(v.first, v.second));
	}
	return s;
}

static void gets_there_and_stays()
{
	for (const double begins : { 0.0, 0.1, 0.4 })
	{
		for (const double strongest : { 110.0, 300.0 })
		{
			Machine m;
			m.begins = begins;
			m.strongest_rpm = strongest;
			Run r{ m, seeder() };
			r.go(8);
			CHECK(State::Holding == r.grains.state());
			CHECK(std::abs(r.off(10)) < 0.03);
			CHECK(r.grains.kg_ha().has_value() && (std::abs(*r.grains.kg_ha() - 150) < 6));
			CHECK(std::abs(r.grains.rpm() - 48) < 2);
			CHECK(r.most_rpm < 48 * 1.3); // also the first time
			r.works = false; // at the end of the field
			r.go(0.1);
			CHECK((0 == r.last.shaft) && (State::Resting == r.grains.state()) && !r.grains.kg_ha().has_value());
			r.go(15);
			r.works = true;
			r.most_rpm = 0;
			r.go(1);
			CHECK(std::abs(r.it.rpm / 48 - 1) < 0.1); // it knows now how strong
			CHECK(std::abs(r.off(3)) < 0.04);
			CHECK(r.most_rpm < 48 * 1.1);
		}
	}
}

static void follows_the_tractor()
{
	Machine m;
	m.begins = 0.3; // as a hydraulic one
	Run r{ m, seeder() };
	r.go(15);
	r.each = [](Run &now) { now.kmh = std::min(12.0, now.kmh + 0.02 * 0.8); };
	CHECK(std::abs(r.off(5)) < 0.05);
	r.go(10);
	CHECK((State::Holding == r.grains.state()) && (std::abs(r.off(5)) < 0.03));
	r.each = [](Run &now) { now.kmh = std::max(5.0, now.kmh - 0.02 * 1.5); };
	CHECK(std::abs(r.off(5)) < 0.05); // it has learnt what lies between
	r.each = [](Run &) {};
	CHECK(r.settings.set(Field::Amount, 2000)); // the driver wants more
	r.go(4);
	CHECK(std::abs(r.off(5)) < 0.03);
	r.kmh = 0.4; // stands still with the sections open
	r.go(0.5);
	CHECK((0 == r.last.shaft) && (State::Resting == r.grains.state()));
}

static void sections()
{
	for (const int shares : { 0, 1 })
	{
		Machine m;
		m.shares = 0 != shares;
		Run r{ m, seeder({ { Field::Shares, shares } }) };
		r.go(15);
		for (const int open : { 2, 1, 3, 4 })
		{
			r.open = open;
			r.go(3);
			CHECK(std::abs(r.off(8)) < 0.04);
			CHECK(std::abs(r.it.rpm - 48.0 * ((0 != shares) ? open / 4.0 : 1)) < 3);
		}
	}
}

static void no_faster_than_it_may()
{
	CHECK(120 == seeder({ { Field::ShaftMost, 500 }, { Field::Impulses, 1000 } }).shaft_most()); // more could not be counted
	Run r{ {}, seeder({ { Field::ShaftMost, 60 }, { Field::ShaftLeast, 20 } }) };
	r.go(10);
	r.kmh = 12;
	r.go(10);
	CHECK((State::Slower == r.grains.state()) && (std::abs(r.it.rpm - 60) < 2));
	r.kmh = 2;
	r.go(10);
	CHECK((State::Faster == r.grains.state()) && (std::abs(r.it.rpm - 20) < 2));
	const auto speeds = r.grains.speeds();
	CHECK((std::abs(speeds.slowest_kmh - 20 / 6.0) < 0.05) && (std::abs(speeds.fastest_kmh - 10) < 0.05));
	// The motor is weaker than the driver says
	Machine weak;
	weak.strongest_rpm = 40;
	Run w{ weak, seeder() };
	w.go(15);
	CHECK((State::NotReached == w.grains.state()) && (std::abs(w.it.rpm - 40) < 1));
	w.kmh = 5;
	w.go(15);
	CHECK((State::Holding == w.grains.state()) && (std::abs(w.off(5)) < 0.03));
}

/// Without impulses it would go on faster and faster. What falls until it notices that is little
static void a_shaft_that_does_not_tell()
{
	Machine torn;
	torn.torn = true;
	Run first{ torn, seeder() };
	first.go(20);
	CHECK((State::Still == first.grains.state()) && (0 == first.last.shaft));
	CHECK(first.it.turned < 10);
	Run later{ {}, seeder() };
	later.go(20);
	later.it.torn = true;
	const double before = later.it.turned;
	later.most_rpm = 0;
	later.go(20);
	CHECK((State::Still == later.grains.state()) && (later.most_rpm < 48 * 1.1) && (later.it.turned - before < 2.5));
	later.it.torn = false;
	later.go(20);
	CHECK((State::Still == later.grains.state()) && (0 == later.last.shaft)); // until somebody has looked at it
	later.grains.again();
	later.go(10);
	CHECK((State::Holding == later.grains.state()) && (std::abs(later.off(5)) < 0.03));
	Machine stone;
	Run stuck{ stone, seeder() };
	stuck.go(20);
	stuck.it.stuck = true;
	stuck.go(3);
	CHECK((State::Still == stuck.grains.state()) && (0 == stuck.last.shaft));
	// A board without such an input
	Grains none{ stuck.settings };
	CHECK(0 == none.update(8.0f, { true, true, true, true }, {}, 0.02).shaft);
	CHECK(State::NoSensor == none.state());
}

static void is_weighed()
{
	for (const double turn_kg : { 0.02, 0.5, 9.0 })
	{
		Machine m;
		m.turn_kg = turn_kg;
		Run r{ m, seeder({ { Field::TurnGives, 0 }, { Field::TryLong, 20 }, { Field::Amount, static_cast<int>(3000 * turn_kg) } }) };
		r.go(5);
		CHECK((State::NotWeighed == r.grains.state()) && (0 == r.it.turned)); // it does not guess
		Settings empty = r.settings;
		CHECK(!r.grains.weighed(empty) && (empty == r.settings)); // nothing fell yet
		const double took = r.weigh();
		CHECK((took > 5) && (took < 60));
		CHECK((r.grains.gave() >= 20) && (r.grains.gave() < 22) && (std::abs(r.grains.gave() * turn_kg / r.bucket - 1) < 0.02));
		CHECK(r.settings.set(Field::Caught, std::lround(r.bucket * 100)));
		CHECK(r.grains.weighed(r.settings));
		CHECK(std::abs(r.settings[Field::TurnGives] / (turn_kg * 10000) - 1) < 0.03);
		r.go(8);
		CHECK((State::Holding == r.grains.state()) && (std::abs(r.off(10)) < 0.04));
		// A finger ends it. What fell until then counts
		r.works = false;
		r.grains.begin_weighing();
		for (int i = 0; i < 200; i++)
		{
			r.last = r.grains.weigh(r.it.feels(), 0.02);
			r.step(0.02);
		}
		const double so_far = r.grains.gave();
		r.go(3);
		CHECK((so_far > 0) && (r.grains.gave() >= so_far) && (r.grains.gave() < so_far + 1.5) && !r.grains.weighing());
		const double then = r.grains.gave();
		r.works = true;
		r.go(5);
		CHECK(then == r.grains.gave()); // the work is not for the bucket
	}
	Machine torn;
	torn.torn = true;
	Run broken{ torn, seeder() };
	CHECK((broken.weigh() < 8) && (State::Still == broken.grains.state()));
}

static void begins_the_next_day()
{
	Machine m;
	m.begins = 0.35;
	Run r{ m, seeder() };
	r.go(12);
	r.kmh = 12;
	r.go(12);
	CHECK(r.grains.learnt(r.settings));
	CHECK(!r.grains.learnt(r.settings)); // once is enough
	Run next{ m, r.settings };
	next.go(1.2);
	CHECK(std::abs(next.it.rpm / 48 - 1) < 0.12);
	CHECK(std::abs(next.off(5)) < 0.04);
	Machine cold = m; // the oil is cold, and it needs more
	cold.begins = 0.55;
	Run winter{ cold, r.settings };
	winter.go(10);
	if (State::Still == winter.grains.state())
	{
		winter.grains.again();
		winter.go(10);
	}
	CHECK((State::Holding == winter.grains.state()) && (std::abs(winter.off(5)) < 0.04));
}

// --- The gate ------------------------------------------------------------------------------------

// 300 kg/ha, 12 m, 8 km/h: 48 kg a minute
static Settings spreader(std::initializer_list<std::pair<Field, int>> values = {})
{
	Settings s = with(Holds::Gate, { { Field::Amount, 3000 }, { Field::RegulatorTravel, 80 }, { Field::TryLong, 30 } });
	for (const auto &v : values)
	{
		CHECK(s.set(v.first, v.second));
	}
	return s;
}

static Machine gate()
{
	Machine m;
	m.gated = true;
	return m;
}

static void weigh_at(Run &r, int opening)
{
	CHECK(r.settings.set(Field::TryGate, opening));
	r.weigh();
	CHECK((State::Resting == r.grains.state()) || (State::NotWeighed == r.grains.state()));
	CHECK(r.settings.set(Field::Caught, std::lround(r.bucket * 100)));
	CHECK(r.grains.weighed(r.settings));
}

static void a_gate()
{
	for (const int shuts : { 0, 1 })
	{
		Machine m = gate();
		m.shutters = 0 == shuts;
		m.trembling = 0.004;
		Run r{ m, spreader({ { Field::GateShuts, shuts } }) };
		r.works = false;
		r.go(3);
		r.works = true;
		r.go(3);
		CHECK((State::NotWeighed == r.grains.state()) && (0 == shuts || r.it.gate < 0.02));
		weigh_at(r, 25);
		CHECK(0 == r.settings[Field::GateGives2]);
		CHECK(std::abs(r.settings[Field::GateGives1] / 10.0 / (400 * std::pow(r.settings[Field::GateAt1] / 1000.0, 1.4)) - 1) < 0.05);
		r.go(8);
		CHECK((State::Holding == r.grains.state()) && (std::abs(r.off(10)) < 0.06));
		CHECK(r.grains.kg_ha().has_value() && (std::abs(*r.grains.kg_ha() - 300) < 15));
		weigh_at(r, 60); // and now it is sure for more, too
		CHECK((0 != r.settings[Field::GateGives2]) && (r.settings[Field::GateAt2] > 580));
		for (const double kmh : { 5.0, 8.0, 12.0, 18.0 })
		{
			r.kmh = kmh;
			r.go(8);
			CHECK((State::Holding == r.grains.state()) && (std::abs(r.off(10)) < 0.05));
		}
		r.works = false;
		const double before = r.it.gate;
		r.go(10);
		CHECK((0 == shuts) ? (std::abs(before - r.it.gate) < 0.02) : (r.it.gate < 0.02));
		const double kg = r.it.kg;
		r.go(60);
		CHECK(r.it.kg - kg < 0.1);
		r.works = true;
		r.go((0 == shuts) ? 0.5 : 6);
		CHECK(std::abs(r.off(5)) < 0.05);
		r.kmh = 0; // standing still it would make a heap
		r.go(8);
		CHECK((0 == shuts) || (r.it.gate < 0.02));
	}
}

static void a_gate_weighed_again()
{
	Settings s = spreader({ { Field::GateAt1, 300 }, { Field::GateGives1, 800 }, { Field::GateAt2, 600 }, { Field::GateGives2, 2100 } });
	Run r{ gate(), s };
	weigh_at(r, 28); // near the first: that one is replaced, and the second stays
	CHECK((std::abs(r.settings[Field::GateAt1] - 280) < 15) && (600 == r.settings[Field::GateAt2]) && (2100 == r.settings[Field::GateGives2]));
	Run other{ gate(), spreader({ { Field::GateAt1, 300 }, { Field::GateGives1, 50000 }, { Field::GateAt2, 600 }, { Field::GateGives2, 50000 } }) };
	weigh_at(other, 50); // a wider gate that gives less than a narrower one: that was another fertiliser
	CHECK((std::abs(other.settings[Field::GateAt1] - 500) < 15) && (0 == other.settings[Field::GateGives2]));
}

static void no_wider_than_it_goes()
{
	Run r{ gate(), spreader({ { Field::GateAt1, 300 }, { Field::GateGives1, 740 } }) };
	r.kmh = 8;
	CHECK(r.settings.set(Field::Amount, 50000));
	r.go(12);
	CHECK((State::Slower == r.grains.state()) && (r.it.gate > 0.97));
	CHECK(r.settings.set(Field::Amount, 5));
	r.go(12);
	CHECK((State::Faster == r.grains.state()) && (r.it.gate > 0.01) && (r.it.gate < 0.05));
	const auto speeds = r.grains.speeds();
	CHECK((speeds.slowest_kmh > 8) && (speeds.fastest_kmh > speeds.slowest_kmh));
}

static void a_gate_that_does_not_obey()
{
	const Settings s = spreader({ { Field::GateAt1, 300 }, { Field::GateGives1, 740 }, { Field::GateShuts, 1 } });
	Machine crossed = gate();
	crossed.crossed = true;
	crossed.gate = 0.5;
	Run c{ crossed, s };
	c.go(20);
	CHECK((State::Backwards == c.grains.state()) && (0 == c.last.gate));
	Machine dead = gate();
	dead.dead = true;
	Run d{ dead, s };
	d.go(20);
	CHECK((State::NotReached == d.grains.state()) && (0 == d.last.gate));
	Machine blind = gate();
	blind.no_sensor = true;
	blind.gate = 0.6;
	Run b{ blind, s };
	b.go(20);
	CHECK((State::NoSensor == b.grains.state()) && (std::abs(b.it.gate - 0.6) < 0.001)); // it stays, nobody knows where it is
	b.works = false;
	b.go(20);
	CHECK((b.it.gate < 0.001) && (0 == b.last.gate)); // but shut is shut
	// The ground wire of its sensor is off: what the sensor gets stands on all of its wires, 4.76 V or more at 10 kilohm
	Machine loose = gate();
	loose.gate = 0.3;
	Run l{ loose, s };
	l.go(10);
	const double stood = l.it.gate;
	l.it.loose = true;
	l.go(20);
	CHECK((State::NoSensor == l.grains.state()) && (std::abs(l.it.gate - stood) < 0.02));
	l.it.loose = false;
	l.go(10);
	CHECK(State::Holding == l.grains.state());
	Grains hand{ s };
	const Grains::Felt at{ {}, 2.0f };
	CHECK((1 == hand.by_hand(1, at, 0.02)) && (0 == hand.by_hand(0, at, 0.02)) && hand.gate().has_value() && (std::abs(*hand.gate() - 0.375) < 0.001));
	// A sensor that gives less the wider it is open
	Machine turned = gate();
	std::swap(turned.shut_v, turned.open_v);
	Run t{ turned, spreader({ { Field::GateAt1, 300 }, { Field::GateGives1, 740 }, { Field::GateShut, 450 }, { Field::GateOpen, 50 } }) };
	t.go(10);
	CHECK((State::Holding == t.grains.state()) && (std::abs(t.off(5)) < 0.06));
}

static void not_ours()
{
	for (const Holds holds : { Holds::Driver, Holds::Pressure })
	{
		const Settings s = with(holds, {});
		Grains g{ s };
		const auto orders = g.update(8.0f, { true, true, true, true }, { Impulses{ 5, 5 }, 2.0f }, 0.02);
		CHECK((State::Off == g.state()) && (0 == orders.shaft) && (0 == orders.gate));
		g.begin_weighing();
		CHECK(!g.weighing() && (0 == g.by_hand(1, {}, 0.02)));
		g.again();
		CHECK(State::Off == g.state());
	}
	CHECK(State::Off == Dose(with(Holds::Gate, {})).state());
}

/// Any motor that a farmer may have, and any shaft
static void every_seeder(unsigned many, bool tell)
{
	std::mt19937 random{ 11 };
	const auto any = [&random](double least, double most) { return std::uniform_real_distribution<double>(least, most)(random); };
	double worst = 0, worst_first = 0;
	for (unsigned i = 0; i < many; i++)
	{
		Machine m;
		m.motor_s = any(0.1, 0.7);
		m.begins = any(0, 0.45);
		m.strongest_rpm = any(105, 300);
		m.impulses = static_cast<int>(any(12, 200));
		m.uneven = any(0, 0.15);
		m.turn_kg = any(0.02, 5);
		const double rpm = any(15, 60), dt = any(0.01, 0.05);
		Run r{ m, seeder({ { Field::TurnGives, static_cast<int>(m.turn_kg * 10000) }, { Field::Impulses, m.impulses }, { Field::Amount, std::max(5, static_cast<int>(m.turn_kg * rpm / 16 * 1000)) } }) };
		r.kmh = 8;
		r.go(15, dt);
		const double first = r.it.turned;
		const double off = std::abs(r.off(20));
		r.kmh = any(6, 12);
		r.go(8, dt);
		const double then = std::abs(r.off(20));
		worst = std::max({ worst, off, then });
		const double should = 15 / 60.0 * r.settings[Field::Amount] / 10.0 * 16 / 100 * 1 / m.turn_kg;
		worst_first = std::max(worst_first, std::abs(first / should - 1));
		if ((State::Holding != r.grains.state()) || (off > 0.04) || (then > 0.04))
		{
			CHECK(!"a seeder whose amount is not held");
			std::cout << i << ": motor " << m.motor_s << " s, begins " << m.begins << ", strongest " << m.strongest_rpm << ", impulses " << m.impulses << ", uneven " << m.uneven << ", rpm " << rpm << ", dt " << dt
					  << ", kmh " << r.kmh << ": " << off << " " << then << " state " << static_cast<int>(r.grains.state()) << std::endl;
		}
	}
	if (tell)
	{
		std::cout << "worst " << worst << ", turns of the first 15 s off by " << worst_first << std::endl;
	}
}

static void every_gate(unsigned many, bool tell)
{
	std::mt19937 random{ 12 };
	const auto any = [&random](double least, double most) { return std::uniform_real_distribution<double>(least, most)(random); };
	double worst = 0;
	for (unsigned i = 0; i < many; i++)
	{
		Machine m = gate();
		const bool shuts = 0 != i % 2;
		m.travel_s = any(4, shuts ? 10 : 30); // one that also shuts has to be quick
		m.power = any(1.0, 1.9);
		m.leaves = any(0, 0.05);
		m.full_kg_min = any(150, 600);
		m.play_s = any(0, 0.2);
		m.trembling = any(0, 0.006);
		Run r{ m, spreader({ { Field::RegulatorTravel, static_cast<int>(m.travel_s * any(8, 13)) }, { Field::GateShuts, shuts ? 1 : 0 } }) };
		const double at = any(0.2, 0.5), kg_min = m.full_kg_min * std::pow((at - m.leaves) / (1 - m.leaves), m.power);
		CHECK(r.settings.set(Field::Amount, std::lround(kg_min / 16 * 100 * 10)));
		weigh_at(r, static_cast<int>(at * 100));
		weigh_at(r, static_cast<int>(at * 170));
		const double finest = m.power * 0.05 / m.travel_s / at; // its motor can not do less than 0.06 s of its way, and a quick one goes far in that
		for (const double kmh : { 8.0, any(8, 13), any(5, 8) }) // at the first opening that was weighed, between the two, and below them
		{
			r.kmh = kmh;
			r.go(12 + m.travel_s); // from shut, with a slow motor
			const double off = std::abs(r.off(20));
			worst = (kmh < 8) ? worst : std::max(worst, off);
			if ((State::Holding != r.grains.state()) || (off > ((kmh < 8) ? 0.12 : 0.045 + finest)))
			{
				CHECK(!"a gate whose amount is not held");
				std::cout << i << ": travel " << m.travel_s << ", power " << m.power << ", leaves " << m.leaves << ", at " << at << ", kmh " << kmh << ": " << off << " state " << static_cast<int>(r.grains.state()) << std::endl;
			}
		}
	}
	if (tell)
	{
		std::cout << "worst gate " << worst << std::endl;
	}
}

int main(int argc, char **argv)
{
	gets_there_and_stays();
	follows_the_tractor();
	sections();
	no_faster_than_it_may();
	a_shaft_that_does_not_tell();
	is_weighed();
	begins_the_next_day();
	a_gate();
	a_gate_weighed_again();
	no_wider_than_it_goes();
	a_gate_that_does_not_obey();
	not_ours();
	const bool tell = argc > 1;
	const unsigned many = tell ? static_cast<unsigned>(std::atoi(argv[1])) : 60;
	every_seeder(many, tell);
	every_gate(many, tell);
	std::cout << (failed ? "FAILED" : "all right") << std::endl;
	return failed ? 1 : 0;
}
