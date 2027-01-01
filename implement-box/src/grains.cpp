#include "grains.hpp"

#include <algorithm>
#include <cmath>
#include <numeric>

namespace box
{
	namespace
	{
		constexpr double CLOSE = 0.03; ///< A part of the amount that nobody is told of
		constexpr double LEAST_KMH = 1.0;
		constexpr double WEIGHS_KMH = 8; ///< The shaft turns as it will at this speed
		constexpr double LEAST_OPEN = 0.03; ///< In a narrower gap the grains get stuck
		constexpr double CURVE = 1.5; ///< A gate gives with this power of its opening, until two openings were weighed
		constexpr double FOLLOWS_S = 0.15; ///< From the motor of the gate to its sensor
		constexpr double CHANGED = 0.01; ///< What counts as an answer of that sensor
		constexpr double LEAST_V = 0.1, MOST_V = 4.9; ///< A torn wire gives less, and a short circuit more
		constexpr double BEYOND_V = 0.2; ///< So much further than its two ends it may be. Without its ground wire a sensor gives 4.76 V or more, wherever the gate is
		constexpr double LEAST_RANGE_V = 0.3;

		Turning::Way gate_of(const Settings &settings)
		{
			const double travel_s = settings[Field::RegulatorTravel] / 10.0;
			return { 1, travel_s, 1 / travel_s, FOLLOWS_S, 0.01, std::max(0.004, 0.6 * Turning::SHORTEST_S / travel_s) };
		}
	}

	Grains::Grains(const Settings &settingsToUse) :
	  settings(settingsToUse),
	  holds(settingsToUse.holds()),
	  now(((Holds::Shaft == holds) || (Holds::Gate == holds)) ? State::Resting : State::Off),
	  shaft(settingsToUse[Field::Impulses], settingsToUse.shaft_most()),
	  motor(gate_of(settingsToUse))
	{
		const double least = settings[Field::ShaftLeast], most = settings.shaft_most();
		const double atLeast = settings[Field::DriveLeast] / 1000.0, atMost = settings[Field::DriveMost] / 1000.0;
		if ((atMost > atLeast) && (most > least))
		{
			shaft.knows({ most, atMost, (atMost - atLeast) / (most - least) });
		}
	}

	bool Grains::learnt(Settings &into) const
	{
		const auto line = shaft.known();
		const double least = settings[Field::ShaftLeast], most = settings.shaft_most();
		if (!line.has_value() || (most <= least))
		{
			return false;
		}
		const auto part = [&line](double rpm) { return static_cast<std::int32_t>(std::lround(std::clamp(line->at(rpm), 0.0, 1.0) * 1000)); };
		const std::int32_t atLeast = part(least), atMost = part(most);
		if ((std::abs(atLeast - into[Field::DriveLeast]) < 50) && (std::abs(atMost - into[Field::DriveMost]) < 50))
		{
			return false; // nearly as before: not worth a place in the memory
		}
		return into.set(Field::DriveLeast, atLeast) && into.set(Field::DriveMost, atMost);
	}

	// --- What comes out ----------------------------------------------------------------------------

	bool Grains::known() const
	{
		return 0 != settings[(Holds::Shaft == holds) ? Field::TurnGives : Field::GateGives1];
	}

	double Grains::width_m(const std::vector<bool> &open) const
	{
		double all = 0, those = 0;
		for (std::size_t i = 0; i < settings.sections(); i++)
		{
			all += settings.width_cm(i) / 100.0;
			those += ((i < open.size()) && open[i]) ? settings.width_cm(i) / 100.0 : 0;
		}
		return ((0 == settings[Field::Shares]) || (those <= 0)) ? all : those;
	}

	double Grains::curve() const
	{
		const double at1 = settings[Field::GateAt1], at2 = settings[Field::GateAt2];
		const double gives1 = settings[Field::GateGives1], gives2 = settings[Field::GateGives2];
		return ((gives1 > 0) && (gives2 > 0) && (at1 != at2)) ? std::clamp(std::log(gives2 / gives1) / std::log(at2 / at1), 0.7, 3.0) : CURVE;
	}

	double Grains::kg_min(double open) const
	{
		const double at1 = settings[Field::GateAt1] / 1000.0, at2 = settings[Field::GateAt2] / 1000.0;
		const bool second = (0 != settings[Field::GateGives2]) && (std::abs(open - at2) < std::abs(open - at1));
		return settings[second ? Field::GateGives2 : Field::GateGives1] / 10.0 * std::pow(open / (second ? at2 : at1), curve());
	}

	double Grains::opening_for(double kg) const
	{
		const double gives1 = settings[Field::GateGives1] / 10.0, gives2 = settings[Field::GateGives2] / 10.0;
		const bool second = (gives2 > 0) && (std::abs(kg - gives2) < std::abs(kg - gives1));
		return settings[second ? Field::GateAt2 : Field::GateAt1] / 1000.0 * std::pow(kg / (second ? gives2 : gives1), 1 / curve());
	}

	Dose::Speeds Grains::speeds() const
	{
		const double turn_kg = settings[Field::TurnGives] / 10000.0;
		const double per_kmh = settings[Field::Amount] / 10.0 * width_m({}) / 600;
		const bool turns = Holds::Shaft == holds;
		return { static_cast<float>((turns ? settings[Field::ShaftLeast] * turn_kg : kg_min(LEAST_OPEN)) / per_kmh),
			static_cast<float>((turns ? settings.shaft_most() * turn_kg : kg_min(1)) / per_kmh) };
	}

	// --- While it works ----------------------------------------------------------------------------

	bool Grains::answers(std::optional<float> gate_v)
	{
		return gate_v.has_value() && (*gate_v >= LEAST_V) && (*gate_v <= MOST_V);
	}

	void Grains::feel(const Felt &felt, double elapsed_s)
	{
		const double shut = settings[Field::GateShut] / 100.0, open = settings[Field::GateOpen] / 100.0, range = open - shut;
		const bool whole = answers(felt.gate_v) && (*felt.gate_v >= std::min(shut, open) - BEYOND_V) && (*felt.gate_v <= std::max(shut, open) + BEYOND_V) && (std::abs(range) >= LEAST_RANGE_V);
		opening = whole ? std::optional<float>(static_cast<float>(std::clamp((*felt.gate_v - shut) / range, 0.0, 1.0))) : std::nullopt;
		if (whole)
		{
			blind_s = 0;
			if (std::abs(*opening - felt_gate) > CHANGED)
			{
				felt_gate = *opening;
				motor.feels();
			}
		}
		if (counts && (Holds::Shaft == holds))
		{
			given = shaft.turned() - began;
			counts = (Weighing::None != step) || !shaft.stands(); // it runs out a little
		}
		else if (counts && whole)
		{
			given += std::pow(*opening / (settings[Field::TryGate] / 100.0), curve()) * elapsed_s;
		}
	}

	int Grains::set(double aim, double elapsed_s)
	{
		const int way = motor.update(aim, *opening, elapsed_s);
		now = (Turning::Trouble::Backwards == motor.trouble()) ? State::Backwards : ((Turning::Trouble::NotReached == motor.trouble()) ? State::NotReached : now);
		return way;
	}

	int Grains::shut(double elapsed_s)
	{
		if ((Holds::Gate != holds) || (0 == settings[Field::GateShuts]))
		{
			motor.rest();
			return 0; // others shut it, and it stays where it is, so that the amount is right when it goes on
		}
		if (opening.has_value())
		{
			return set(0, elapsed_s);
		}
		// Nobody knows where it stands. But shut is shut: once its whole way, and its motor stops at the end by itself
		const bool goes = blind_s < settings[Field::RegulatorTravel] / 10.0 * 1.2;
		blind_s += elapsed_s;
		return goes ? -1 : 0;
	}

	Grains::Orders Grains::update(std::optional<float> speed_kmh, const std::vector<bool> &open, const Felt &felt, double elapsed_s)
	{
		step = Weighing::None;
		counts = counts && (Holds::Shaft == holds);
		feel(felt, elapsed_s);
		amount.reset();
		Orders orders;
		if (State::Off == now)
		{
			return orders;
		}
		const double speed = speed_kmh.value_or(0.0f);
		const bool gives = (std::find(open.begin(), open.end(), true) != open.end()) && (speed >= LEAST_KMH);
		const bool feels = (Holds::Shaft == holds) ? felt.shaft.has_value() : opening.has_value();
		const double per_kg = width_m(open) * speed / 600; // kg/min for one kg/ha
		const double wanted = settings[Field::Amount] / 10.0 * per_kg;
		const bool stays = (State::Still == now) || (State::Backwards == now);
		if (!gives || !known() || !feels || stays)
		{
			now = stays ? now : (!known() ? State::NotWeighed : (!feels ? State::NoSensor : State::Resting));
			orders.shaft = shaft.update(0, felt.shaft, elapsed_s);
			orders.gate = (!gives || !known()) ? shut(elapsed_s) : 0;
			return orders;
		}

		if (Holds::Shaft == holds)
		{
			const double turn_kg = settings[Field::TurnGives] / 10000.0;
			const double most = settings.shaft_most(), least = std::min<double>(settings[Field::ShaftLeast], most), rpm = wanted / turn_kg;
			orders.shaft = shaft.update(std::clamp(rpm, least, most), felt.shaft, elapsed_s);
			amount = static_cast<float>(shaft.rpm() * turn_kg / per_kg);
			now = (rpm < least * (1 - CLOSE)) ? State::Faster : ((rpm > most * (1 + CLOSE)) ? State::Slower : State::Holding);
			now = (Shaft::Trouble::Still == shaft.trouble()) ? State::Still : ((Shaft::Trouble::TooSlow == shaft.trouble()) ? State::NotReached : now);
		}
		else
		{
			const double aim = opening_for(wanted);
			now = (aim < LEAST_OPEN * (1 - CLOSE)) ? State::Faster : ((aim > 1 + CLOSE) ? State::Slower : State::Holding);
			orders.gate = set(std::clamp(aim, LEAST_OPEN, 1.0), elapsed_s);
			amount = static_cast<float>(kg_min(*opening) / per_kg);
		}
		return orders;
	}

	int Grains::by_hand(int to, const Felt &felt, double elapsed_s)
	{
		if (Holds::Gate != holds)
		{
			return 0;
		}
		feel(felt, elapsed_s);
		now = State::Resting;
		return motor.by_hand(to, elapsed_s);
	}

	void Grains::again()
	{
		if (State::Off != now)
		{
			now = State::Resting;
			shaft.again();
			motor.by_hand(0, 0);
		}
	}

	// --- While it is weighed -----------------------------------------------------------------------

	void Grains::begin_weighing()
	{
		if (State::Off == now)
		{
			return;
		}
		again();
		given = 0;
		there_s = 0;
		began = shaft.turned();
		step = (Holds::Shaft == holds) ? Weighing::Gives : Weighing::Sets;
		counts = (Holds::Shaft == holds) || (0 != settings[Field::GateShuts]);
	}

	Grains::Orders Grains::weigh(const Felt &felt, double elapsed_s)
	{
		feel(felt, elapsed_s);
		amount.reset();
		Orders orders;
		const bool enough = given >= settings[Field::TryLong];
		if (Holds::Shaft == holds)
		{
			const double most = settings.shaft_most(), least = std::min<double>(settings[Field::ShaftLeast], most);
			const double rpm = known() ? settings[Field::Amount] / 10.0 * width_m({}) * WEIGHS_KMH / 600 / (settings[Field::TurnGives] / 10000.0) : (least + most) / 2;
			step = ((Weighing::Gives == step) && enough) ? Weighing::Ends : step;
			orders.shaft = shaft.update((Weighing::Gives == step) ? std::clamp(rpm, least, most) : 0, felt.shaft, elapsed_s);
			orders.open = true;
			now = !felt.shaft.has_value() ? State::NoSensor : ((Shaft::Trouble::Still == shaft.trouble()) ? State::Still : State::Resting);
			step = ((State::Resting != now) || ((Weighing::Ends == step) && shaft.stands())) ? Weighing::None : step;
			return orders;
		}

		if (!opening.has_value())
		{
			now = State::NoSensor;
			step = Weighing::None;
			return orders;
		}
		const bool shuts = 0 != settings[Field::GateShuts];
		const double aim = settings[Field::TryGate] / 100.0;
		if (Weighing::Sets == step)
		{
			orders.gate = set(aim, elapsed_s);
			there_s = motor.there(aim, *opening) ? there_s + elapsed_s : 0;
			step = (there_s > 2 * FOLLOWS_S) ? Weighing::Gives : step;
			counts = shuts || (Weighing::Gives == step);
		}
		else if ((Weighing::Gives == step) && enough)
		{
			step = Weighing::Ends;
			counts = shuts;
			there_s = 0;
		}
		if (Weighing::Gives == step)
		{
			weighedAt = *opening;
		}
		if (Weighing::Ends == step)
		{
			orders.gate = shut(elapsed_s);
			there_s = (!shuts || motor.there(0, *opening)) ? there_s + elapsed_s : 0;
			step = (there_s > 2 * FOLLOWS_S) ? Weighing::None : step;
		}
		step = (State::Resting != now) ? Weighing::None : step;
		orders.open = (Weighing::Gives == step) || (shuts && (Weighing::None != step));
		counts = counts && (Weighing::None != step);
		return orders;
	}

	bool Grains::weighed(Settings &into) const
	{
		if (weighing() || (given < 1))
		{
			return false; // nothing has fallen
		}
		const double kg = into[Field::Caught] / 100.0;
		if (Holds::Shaft == holds)
		{
			const auto gives = std::lround(kg * 10000 / given);
			return (gives > 0) && into.set(Field::TurnGives, gives);
		}
		const auto at = std::lround(weighedAt * 1000), gives = std::lround(kg * 600 / given);
		const std::int32_t at1 = into[Field::GateAt1], at2 = into[Field::GateAt2];
		const bool first = 0 != into[Field::GateGives1], second = 0 != into[Field::GateGives2];
		const auto near = [at](std::int32_t other) { return std::abs(at - other) < std::max<long>(50, at / 5); };
		const bool intoSecond = first && !near(at1) && (!second || near(at2) || (std::abs(at - at2) < std::abs(at - at1)));
		const std::int32_t otherAt = intoSecond ? at1 : at2, otherGives = into[intoSecond ? Field::GateGives1 : Field::GateGives2];
		Settings changed = into;
		if ((gives < 1) || !changed.set(intoSecond ? Field::GateAt2 : Field::GateAt1, at) || !changed.set(intoSecond ? Field::GateGives2 : Field::GateGives1, gives))
		{
			return false;
		}
		if ((0 != otherGives) && (static_cast<double>(at - otherAt) * static_cast<double>(gives - otherGives) <= 0))
		{
			// A wider gate gives more. So it is another fertiliser, and what was weighed of the one before is worth nothing now
			changed.set(Field::GateAt1, at);
			changed.set(Field::GateGives1, gives);
			changed.set(Field::GateGives2, 0);
		}
		into = changed;
		return true;
	}
}
