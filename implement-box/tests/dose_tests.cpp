// The dose, held on made-up sprayers. No library:
//   g++ -std=c++17 -Isrc tests/dose_tests.cpp src/dose.cpp src/turning.cpp src/settings.cpp
#include "dose.hpp"

#include <algorithm>
#include <cmath>
#include <cstring>
#include <functional>
#include <iostream>
#include <random>

using namespace box;
using State = Dose::State;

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
	CHECK(s.set(Field::Regulator, 1));
	for (const auto &v : values)
	{
		CHECK(s.set(v.first, v.second));
	}
	return s;
}

/// The pump's litres go through the open nozzles, the stirring, and the regulating valve back into the tank, all with the root of the pressure
struct Sprayer
{
	double nozzles = 48, gives = 1.18, at = 3; ///< Litres a minute of one nozzle, at so many bar
	int sections = 6, open = 6;
	double pump = 90, relief = 10, stirring = 0.05;
	double travel_s = 7, back = 0.5; ///< How far the regulating valve is open
	double valve_s = 0.6, delay_s = 0.25, off_bar = 0, trembling = 0, play_s = 0;
	bool equalised = false; ///< What a shut section does not spray goes back into the tank
	bool crossed = false; ///< The two wires of the motor
	std::optional<double> instead_ma; ///< The sensor or its wire is broken

	double bar = 0, felt = 0, really = 6;
	int last = 0;
	double slack_s = 0;
	std::mt19937 random{ 1 };

	double full() const { return nozzles * gives / std::sqrt(at); } ///< Litres of all nozzles at 1 bar

	void step(int way, double dt)
	{
		way = crossed ? -way : way;
		if ((0 != way) && (way != last))
		{
			slack_s = play_s; // the spindle has some play when it turns round
			last = way;
		}
		const double moves = std::max(0.0, dt - slack_s);
		slack_s = std::max(0.0, slack_s - dt);
		back = std::clamp(back - way * ((0 != way) ? moves : 0.0) / travel_s, 0.0, 1.0);
		const double step = dt / valve_s * sections;
		really += std::clamp(open - really, -step, step);
		const double all = full() * (equalised ? 1.0 : really / sections + stirring) + 2.5 * pump * back * back;
		bar = std::min(relief, std::pow(pump / std::max(all, 1e-6), 2));
		felt += (bar - felt) * std::min(1.0, dt / delay_s);
	}

	std::optional<float> ma(double range)
	{
		const double noise = std::normal_distribution<double>(0, 1)(random) * trembling;
		return static_cast<float>(instead_ma.value_or(4 + 16 * std::max(0.0, felt + off_bar + noise) / range));
	}

	double litres_ha(double kmh) const { return gives * std::sqrt(bar / at) * 600 / (kmh * 0.5); }
};

struct Run
{
	Sprayer it;
	Settings settings;
	Dose dose{ settings };
	int litres = 200;
	double kmh = 7.5, t = 0;
	bool spraying = true;
	int starts = 0, last = 0;
	double ran_s = 0;
	std::function<void(Run &)> each = [](Run &) {};

	void go(double seconds, double dt = 0.02)
	{
		for (const double end = t + seconds; t < end; t += dt)
		{
			each(*this);
			const int way = dose.update(litres, static_cast<float>(kmh), spraying, it.ma(settings[Field::SensorRange]), dt);
			CHECK((way >= -1) && (way <= 1));
			starts += ((0 != way) && (way != last)) ? 1 : 0;
			ran_s += (0 != way) ? dt : 0;
			last = way;
			it.step(way, dt);
		}
	}
	double off() const { return it.litres_ha(kmh) / litres - 1; }
};

static void gets_there_and_stays()
{
	for (const double back : { 0.0, 0.3, 1.0 })
	{
		Run r{ {}, with({}) };
		r.it.back = back;
		r.go(15);
		CHECK(std::abs(r.off()) < 0.05);
		CHECK(State::Holding == r.dose.state());
		CHECK(r.dose.litres_ha().has_value() && (std::abs(*r.dose.litres_ha() / r.it.litres_ha(r.kmh) - 1) < 0.03));
		CHECK(r.dose.bar().has_value() && (std::abs(*r.dose.bar() - r.it.bar) < 0.1));
		r.starts = 0;
		r.go(600);
		CHECK(0 == r.starts); // nothing changes, so the motor rests
		CHECK(std::abs(r.off()) < 0.05);
	}
}

static void follows()
{
	Run r{ {}, with({}) };
	r.go(15);
	r.kmh = 6; // the tractor goes slower
	r.go(8);
	CHECK(std::abs(r.off()) < 0.05);
	r.litres = 220; // the driver wants more
	r.go(8);
	CHECK(std::abs(r.off()) < 0.05);
	for (const int open : { 3, 1, 6, 5, 6 }) // and nobody tells it that there are fewer sections
	{
		r.it.open = open;
		r.go(12);
		CHECK(std::abs(r.off()) < 0.05);
	}
}

static void not_while_nothing_sprays()
{
	Run r{ {}, with({}) };
	r.go(15);
	const double back = r.it.back;
	r.spraying = false;
	r.it.open = 0;
	r.starts = 0;
	r.go(60);
	CHECK((0 == r.starts) && (back == r.it.back) && (State::Resting == r.dose.state()) && !r.dose.litres_ha().has_value());
	r.spraying = true;
	r.it.open = 6;
	r.go(2);
	CHECK(std::abs(r.off()) < 0.06); // it stands right already
	r.kmh = 0.3; // stands still with the valves open
	r.starts = 0;
	r.go(10);
	CHECK((0 == r.starts) && (State::Resting == r.dose.state()));

	Dose mine{ with({}) };
	CHECK(0 == mine.update(200, std::nullopt, true, 8.0f, 0.02));
	CHECK(State::NoSensor == mine.state());
}

static void no_further_than_the_nozzle_bears()
{
	Run r{ {}, with({}) };
	r.go(15);
	r.kmh = 4;
	r.go(20);
	CHECK((State::Faster == r.dose.state()) && (r.it.bar > 1.35) && (r.it.bar < 1.65));
	r.starts = 0;
	r.go(60);
	CHECK(0 == r.starts);
	r.kmh = 12;
	r.go(20);
	CHECK((State::Slower == r.dose.state()) && (r.it.bar > 4.6) && (r.it.bar < 5.4));
	r.kmh = 7.5;
	r.go(10);
	CHECK((State::Holding == r.dose.state()) && (std::abs(r.off()) < 0.05));
}

/// The pressure that the driver allows is more than the sensor can tell
static void no_further_than_the_sensor_tells()
{
	Run r{ {}, with({ { Field::SensorRange, 4 }, { Field::PressureMost, 80 } }) };
	r.kmh = 12;
	double most = 0;
	r.each = [&most](Run &now) { most = std::max(most, now.it.bar); };
	r.go(60);
	CHECK((State::Slower == r.dose.state()) && (r.it.bar > 3.5) && (most < 4.3));
	Run least{ {}, with({ { Field::PressureLeast, 60 }, { Field::PressureMost, 40 } }) }; // the wrong way round: no more than the most
	least.go(20);
	CHECK((least.it.bar > 3.7) && (least.it.bar < 4.3));
}

static void by_hand()
{
	Dose d{ with({}) };
	CHECK(1 == d.by_hand(1, 0.02) && 1 == d.by_hand(1, 0.02) && 0 == d.by_hand(0, 0.02) && 1 == d.by_hand(1, 0.02));
	CHECK(0 == d.by_hand(-1, 0.02)); // no turning round without a pause
	int waited = 0;
	while ((0 == d.by_hand(-1, 0.02)) && (waited < 100))
	{
		waited++;
	}
	CHECK((waited > 15) && (waited < 30));
	CHECK(0 == Dose(Settings()).by_hand(1, 0.02)); // there is no such valve

	Run w{ {}, with({}) };
	w.it.crossed = true;
	w.it.back = 0.35;
	w.go(20);
	CHECK(State::Backwards == w.dose.state());
	w.it.crossed = false; // somebody has swapped the wires, and tries them
	CHECK(1 == w.dose.by_hand(1, 0.02));
	w.it.back = 0.5;
	w.go(20);
	CHECK((State::Holding == w.dose.state()) && (std::abs(w.off()) < 0.05));
}

/// Whatever happens: the motor never turns round without a pause, and never runs while nothing is sprayed or the sensor is silent
static void anything()
{
	std::mt19937 random(7);
	for (int trial = 0; trial < 300; trial++)
	{
		Dose d{ with({ { Field::RegulatorTravel, 20 + static_cast<int>(random() % 580) } }) };
		int last = 0;
		double still = 9;
		bool spraying = true;
		std::optional<float> speed = 8.0f, ma = 8.0f;
		int litres = 200;
		for (int i = 0; i < 3000; i++)
		{
			const double dt = (0 == random() % 50) ? 0.4 : 0.02;
			switch (random() % 200)
			{
				case 0: spraying = !spraying; break;
				case 1: speed = (0 == random() % 4) ? std::optional<float>() : std::optional<float>(static_cast<float>(random() % 200) / 10.0f); break;
				case 2: case 3: case 4: case 5: ma = (0 == random() % 6) ? std::optional<float>() : std::optional<float>(static_cast<float>(random() % 250) / 10.0f); break;
				case 6: litres = 20 + static_cast<int>(random() % 1980); break;
				default: break;
			}
			const int way = d.update(litres, speed, spraying, ma, dt);
			if (0 != way)
			{
				CHECK(spraying && speed.has_value() && (*speed >= 1.0f) && ma.has_value() && (*ma >= 3.6f) && (*ma <= 21.0f));
				CHECK((way == last) || (still >= 0.35));
				last = way;
				still = 0;
			}
			else
			{
				still += dt;
			}
		}
	}
}

static void a_sensor_that_is_not_whole()
{
	for (const double ma : { 0.0, 3.0, 23.0 })
	{
		Run r{ {}, with({}) };
		r.go(15);
		const double back = r.it.back;
		r.it.instead_ma = ma;
		r.go(0.02);
		r.starts = 0;
		r.go(30);
		CHECK((0 == r.starts) && (std::abs(back - r.it.back) < 0.02) && (State::NoSensor == r.dose.state()));
		CHECK(!r.dose.bar().has_value() && !r.dose.litres_ha().has_value());
		r.it.instead_ma.reset();
		r.go(10);
		CHECK((State::Holding == r.dose.state()) && (std::abs(r.off()) < 0.05));
	}
	Dose none{ with({}) };
	CHECK((0 == none.update(200, 8.0f, true, std::nullopt, 0.02)) && (State::NoSensor == none.state()));
}

static void wires_the_wrong_way_round()
{
	for (const double back : { 0.1, 0.35, 0.5, 0.8 })
	{
		for (const double kmh : { 5.0, 7.5, 9.0 })
		{
			Run w{ {}, with({}) };
			w.it.back = back;
			w.it.crossed = true;
			w.kmh = kmh;
			w.go(40);
			w.ran_s = 0;
			w.go(60);
			CHECK((State::Backwards == w.dose.state()) ? (0 == w.ran_s) : ((State::NotReached == w.dose.state()) && (w.ran_s < 25)));
		}
	}
	Run w{ {}, with({}) };
	w.it.crossed = true;
	w.it.back = 0.35;
	w.go(20);
	CHECK(State::Backwards == w.dose.state());
}

static void a_pump_that_is_too_weak()
{
	Run r{ {}, with({}) };
	r.go(15);
	r.it.pump = 30;
	r.go(40);
	CHECK(State::NotReached == r.dose.state());
	r.ran_s = 0;
	r.go(60);
	CHECK(r.ran_s < 25); // it does not push against its end all day
	r.it.pump = 90;
	r.go(30);
	CHECK((State::Holding == r.dose.state()) && (std::abs(r.off()) < 0.05));
}

/// The hole of the sensor is clogged: it tells the same pressure whatever the valve does. Nobody must turn it up to its end for that
static void a_sensor_that_tells_nothing()
{
	for (const double ma : { 4.0, 5.9 })
	{
		Run r{ {}, with({}) };
		r.go(15);
		const double back = r.it.back;
		r.each = [ma](Run &w) { w.it.instead_ma = ma + std::normal_distribution<double>(0, 0.01)(w.it.random); };
		r.go(20);
		CHECK(State::NotReached == r.dose.state());
		r.go(300);
		for (int turn = 0; turn < 20; turn++) // and not a little more on every headland
		{
			r.spraying = false;
			r.go(10);
			r.spraying = true;
			r.go(20);
		}
		CHECK((State::NotReached == r.dose.state()) && (r.it.back > 0) && (back - r.it.back < 0.95));
		CHECK(r.ran_s < 20);
	}
}

/// The sections are open before the pump runs: it does not shut the way back meanwhile, or the pressure would jump up when the pump comes
static void a_pump_that_comes_later()
{
	Run r{ {}, with({}) };
	r.it.pump = 0.001;
	r.go(60);
	CHECK(State::NotReached == r.dose.state());
	CHECK(r.it.back > 0.25);
	r.it.pump = 90;
	r.go(20);
	CHECK((State::Holding == r.dose.state()) && (std::abs(r.off()) < 0.05));
}

static void not_ours()
{
	Settings s;
	Dose d(s);
	for (int i = 0; i < 1000; i++)
	{
		CHECK(0 == d.update(200, 8.0f, true, 5.0f, 0.02));
	}
	CHECK((State::Off == d.state()) && d.bar().has_value());
	CHECK(!s.regulator().has_value() && (4 == s.relays()));
	const auto at = [](std::initializer_list<std::pair<Field, int>> values) { return with(values).regulator().value(); };
	CHECK((4 == at({})) && (6 == with({}).relays()));
	CHECK(6 == at({ { Field::Sections, 5 } })); // begins a pair
	CHECK(8 == at({ { Field::Sections, 7 }, { Field::MainValve, 1 } }));
	CHECK(14 == at({ { Field::Sections, 6 }, { Field::Motor, 1 }, { Field::MainValve, 1 } }));
	CHECK(!with({ { Field::Sections, 16 }, { Field::Motor, 1 } }).possible());
}

/// A field with its headlands, on sprayers of every kind. @returns how far off the dose is on average on the sections that are open
static double field(unsigned seed, bool held, double *starts = nullptr, bool tell = false)
{
	std::mt19937 random(seed);
	const auto any = [&random](double from, double to) { return std::uniform_real_distribution<double>(from, to)(random); };
	Run r{ {}, with({ { Field::RegulatorTravel, static_cast<int>(any(50, 140)) }, { Field::SensorRange, (0 == random() % 2) ? 10 : 16 } }) };
	Sprayer &it = r.it;
	it.random.seed(seed + 1);
	it.sections = it.open = 5 + static_cast<int>(random() % 4);
	it.really = it.sections;
	it.nozzles = it.sections * (4 + static_cast<int>(random() % 3));
	it.travel_s = r.settings[Field::RegulatorTravel] / 10.0 * any(0.7, 1.4); // the driver has not measured it well
	const double kmh = any(6, 8.3);
	it.pump = it.nozzles * (200 * kmh * 0.5 / 600) * any(1.3, 2.2);
	it.valve_s = any(0.1, 2);
	it.delay_s = any(0.1, 0.5);
	it.off_bar = any(-0.1, 0.1);
	it.trembling = any(0, 0.08);
	it.play_s = any(0, 0.15);
	it.equalised = 0 == random() % 3;
	it.back = any(0.1, 0.9);
	const double pump = it.pump, dt = any(0.01, 0.06), swings = any(0.03, 0.12);
	double off = 0, seconds = 0;
	r.each = [&](Run &now) {
		const double round = std::fmod(now.t, 120);
		now.it.open = (round < 30) ? now.it.sections : ((round < 45) ? now.it.sections / 2 : ((round < 60) ? now.it.sections : ((round < 70) ? 0 : ((round < 80) ? 2 : now.it.sections))));
		now.spraying = now.it.open > 0;
		now.kmh = kmh * (1 + swings * std::sin(now.t / 9)) * (((round > 62) && (round < 75)) ? 0.8 : 1);
		now.it.pump = pump * (1 + 0.5 * swings * std::sin(now.t / 9 + 0.5)); // the pump turns with the engine
		if (!held)
		{
			now.spraying = false; // the same sprayer, and nobody touches its valve after it was set once
		}
		if ((now.t > 20) && (now.it.open > 0) && (now.it.really > 0.5))
		{
			off += std::abs(now.off()) * dt;
			seconds += dt;
		}
	};
	if (!held)
	{
		const double wanted = 3 * std::pow(200 * kmh * 0.5 / 600 / 1.18, 2), g = it.pump / std::sqrt(wanted) - it.full() * (1 + (it.equalised ? 0 : it.stirring));
		it.back = std::sqrt(std::max(0.0, g) / 2.5 / it.pump);
	}
	r.go(480, dt);
	CHECK(!held || (State::Backwards != r.dose.state()));
	if (starts)
	{
		*starts = r.starts / 480.0 * 3600;
	}
	if (tell)
	{
		std::cout << seed << ": " << off / seconds << " equalised " << it.equalised << " travel " << it.travel_s << " delay " << it.delay_s << " valves " << it.valve_s << " trembling " << it.trembling << " " << static_cast<int>(r.dose.state()) << std::endl;
	}
	return off / seconds;
}

static void every_sprayer(unsigned many, bool tell)
{
	std::vector<double> held, left, starts;
	for (unsigned seed = 0; seed < many; seed++)
	{
		double times = 0;
		held.push_back(field(seed, true, &times));
		left.push_back(field(seed, false));
		starts.push_back(times);
		if (held.back() > 0.12)
		{
			field(seed, true, nullptr, true);
		}
	}
	for (auto *v : { &held, &left, &starts })
	{
		std::sort(v->begin(), v->end());
	}
	const auto at = [](const std::vector<double> &v, double part) { return v[static_cast<std::size_t>(part * (v.size() - 1))]; };
	if (tell)
	{
		std::cout << "off on average: held " << at(held, .5) << ", worst twentieth " << at(held, .95) << ", worst " << held.back() << "; valve left alone " << at(left, .5) << ", " << at(left, .95)
		          << "; starts of the motor an hour " << at(starts, .5) << ", " << at(starts, .95) << std::endl;
	}
	CHECK(at(held, .5) < 0.06);
	CHECK(at(held, .95) < 0.10);
	CHECK(held.back() < 0.15);
}

/// Between which speeds the nozzles can give the dose. The driver sees it before anything is out of reach
static void how_fast()
{
	for (const int litres : { 20, 170, 200, 400 })
	{
		const Settings settings = with({ { Field::PressureLeast, 15 }, { Field::PressureMost, 50 } });
		const Dose::Speeds speeds = Dose(settings).speeds(litres);
		CHECK(speeds.slowest_kmh < speeds.fastest_kmh);
		for (const auto &v : { std::make_pair(speeds.slowest_kmh, 1.5), std::make_pair(speeds.fastest_kmh, 5.0) })
		{
			Sprayer it;
			it.bar = v.second;
			CHECK(std::abs(it.litres_ha(v.first) / litres - 1) < 0.001);
		}
		CHECK(0 == speeds.part(speeds.slowest_kmh - 1));
		CHECK(0 == speeds.part(std::nullopt));
		CHECK(1 == speeds.part(speeds.fastest_kmh + 1));
		CHECK(std::abs(speeds.part((speeds.slowest_kmh + speeds.fastest_kmh) / 2) - 0.5f) < 0.001f);
		if (litres < 100)
		{
			continue; // faster than the made-up tractor is to go
		}
		// What it says is what the valve does: just inside it holds the dose, just outside it says so
		for (const auto &v : { std::make_pair(speeds.slowest_kmh * 0.93f, State::Faster), std::make_pair(speeds.slowest_kmh * 1.07f, State::Holding),
		                       std::make_pair(speeds.fastest_kmh * 0.93f, State::Holding), std::make_pair(speeds.fastest_kmh * 1.07f, State::Slower) })
		{
			Run r{ {}, settings };
			r.litres = litres;
			r.kmh = v.first;
			r.go(20);
			CHECK(v.second == r.dose.state());
		}
	}
	// One pressure alone, and nothing is divided by zero
	const Dose::Speeds one = Dose(with({ { Field::PressureLeast, 50 }, { Field::PressureMost, 50 } })).speeds(200);
	CHECK(0 == one.part(one.slowest_kmh - 1));
	CHECK(1 == one.part(one.fastest_kmh + 1));
}

int main(int argc, char **argv)
{
	gets_there_and_stays();
	follows();
	not_while_nothing_sprays();
	no_further_than_the_nozzle_bears();
	no_further_than_the_sensor_tells();
	by_hand();
	anything();
	a_sensor_that_is_not_whole();
	wires_the_wrong_way_round();
	a_pump_that_is_too_weak();
	a_sensor_that_tells_nothing();
	a_pump_that_comes_later();
	not_ours();
	how_fast();
	const bool tell = argc > 1;
	every_sprayer(tell ? static_cast<unsigned>(std::atoi(argv[1])) : 200, tell);
	std::cout << (failed ? "FAILED" : "all right") << std::endl;
	return failed ? 1 : 0;
}
