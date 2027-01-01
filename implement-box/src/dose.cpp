#include "dose.hpp"

#include <algorithm>
#include <cmath>

namespace box
{
	namespace
	{
		constexpr double CLOSE = 0.03; ///< So near is right: a part of the pressure's root, and so of the dose
		constexpr double FOLLOWS_S = 0.5; ///< From the motor to what the sensor says of it, with the hose between them
		constexpr double BEGINS_S = 1; ///< Until the valves of the sections are open and the hoses full
		constexpr double SMOOTH_S = 0.15;
		constexpr double SHORTEST_S = 0.06, LONGEST_S = 1.0; ///< A motor does not move at all in less
		constexpr double PART = 0.7; ///< Of the way that it thinks right: rather twice than too far
		constexpr double LEAST_KMH = 1.0;
		constexpr double AGAIN_S = 10;
		constexpr int WRONG = 4;
		/// So much of the valve's way for more, and so long for the play of its spindle, it goes without any answer of the sensor. If that is
		/// clogged, or the pump stands, nobody knows how high the pressure is or will be: it must not go on to the end
		constexpr double DEAF_PART = 0.15, DEAF_S = 0.3;
		constexpr double CHANGED_BAR = 0.05, CHANGED_PART = 0.005; ///< What counts as an answer: in bar, and as a part of the sensor's range
	}

	Dose::Dose(const Settings &settings) :
	  mine(settings.regulator().has_value()),
	  range_bar(settings[Field::SensorRange]),
	  nozzle(settings[Field::NozzleGives] / 100.0),
	  nozzleAt_bar(settings[Field::NozzleAt] / 10.0),
	  spacing_m(settings[Field::NozzleSpacing] / 100.0),
	  // Never more than the sensor can tell: the valve would go on closing for a pressure that nobody ever reads
	  most_bar(std::min(settings[Field::PressureMost] / 10.0, range_bar * 0.95)),
	  least_bar(std::min(settings[Field::PressureLeast] / 10.0, most_bar)),
	  travel_s(settings[Field::RegulatorTravel] / 10.0),
	  begins_s(std::max(BEGINS_S, (0 != settings[Field::Motor]) ? settings[Field::Travel] / 10.0 : 0.0)),
	  now(mine ? State::Resting : State::Off),
	  learnt(std::sqrt(nozzleAt_bar) * 2 / travel_s)
	{
	}

	float Dose::Speeds::part(std::optional<float> speed_kmh) const
	{
		const float above = speed_kmh.value_or(0.0f) - slowest_kmh;
		return (above <= 0) ? 0.0f : std::min(1.0f, above / std::max(fastest_kmh - slowest_kmh, 0.001f));
	}

	Dose::Speeds Dose::speeds(std::int32_t litres_ha) const
	{
		return { static_cast<float>(gives(std::sqrt(least_bar)) / litres_ha), static_cast<float>(gives(std::sqrt(most_bar)) / litres_ha) };
	}

	int Dose::rest(State why)
	{
		now = why;
		run_s = 0;
		wait_s = FOLLOWS_S;
		ran_s = 0;
		since_s = 0;
		return 0;
	}

	int Dose::by_hand(int to, double elapsed_s)
	{
		if (!mine)
		{
			return 0;
		}
		wrong = 0;
		deaf_s = 0;
		rest(State::Resting);
		if (0 != to)
		{
			pause_s = ((0 != hand) && (to != hand)) ? FOLLOWS_S : std::max(0.0, pause_s - elapsed_s);
			hand = to;
		}
		return (pause_s > 0) ? 0 : to;
	}

	int Dose::update(std::int32_t litres_ha, std::optional<float> speed_kmh, bool spraying, std::optional<float> sensor_ma, double elapsed_s)
	{
		// A whole sensor gives 4 mA without pressure, so a torn wire is not taken for that
		const bool whole = sensor_ma.has_value() && (*sensor_ma >= 3.6f) && (*sensor_ma <= 21.0f);
		pressure.reset();
		litres.reset();
		if (whole)
		{
			pressure = static_cast<float>(std::max(0.0, (*sensor_ma - 4.0) / 16.0 * range_bar));
			const double root = std::sqrt(*pressure);
			smooth = measured ? smooth + (root - smooth) * std::min(1.0, elapsed_s / SMOOTH_S) : root;
			if (std::abs(smooth * smooth - felt_bar) > std::max(CHANGED_BAR, CHANGED_PART * range_bar))
			{
				felt_bar = smooth * smooth;
				deaf_s = 0;
			}
		}
		measured = whole;
		const double speed = speed_kmh.value_or(0.0f);
		const bool moves = speed >= LEAST_KMH;
		if (whole && spraying && moves)
		{
			litres = static_cast<float>(gives(smooth) / speed);
		}
		if (!mine)
		{
			return 0;
		}
		if (State::Backwards == now)
		{
			return 0; // until somebody has looked at it: with its wires like this it would go on to the end
		}
		if (!whole || (spraying && !speed_kmh.has_value()))
		{
			return rest(State::NoSensor);
		}
		if (!spraying || !moves)
		{
			sprayed = false;
			return rest(State::Resting);
		}
		if (!sprayed)
		{
			sprayed = true;
			rest(State::Holding);
			wait_s = begins_s;
		}

		const double wanted = litres_ha * speed / gives(1);
		const double least = std::sqrt(least_bar), most = std::sqrt(most_bar), aim = std::clamp(wanted, least, most);
		const double missing = aim - smooth;
		const bool there = std::abs(missing) <= CLOSE * aim;
		if (there)
		{
			since_s = 0;
			pause_s = 0;
		}
		if ((State::NotReached != now) || there)
		{
			now = (wanted < least * (1 - CLOSE)) ? State::Faster : ((wanted > most * (1 + CLOSE)) ? State::Slower : State::Holding);
		}

		if (run_s > 0)
		{
			run_s -= elapsed_s;
			ran_s += elapsed_s;
			since_s += elapsed_s;
			deaf_s += (way > 0) ? elapsed_s : 0;
			if ((run_s > 0) && (way * missing > 0)) // past it already: stop at once
			{
				return way;
			}
			run_s = 0;
			wait_s = FOLLOWS_S;
			return 0;
		}
		if (wait_s > 0)
		{
			wait_s -= elapsed_s;
			return 0;
		}
		if (ran_s > 0)
		{
			const double came = (smooth - before) * way / ran_s;
			const double most_of_it = std::sqrt(range_bar) * 4 / travel_s;
			if (came > 0)
			{
				learnt = std::clamp((learnt + came) / 2, most_of_it / 200, most_of_it);
				wrong = 0;
			}
			else if (came * ran_s < -CLOSE * aim)
			{
				wrong++;
			}
			ran_s = 0;
			if (wrong >= WRONG)
			{
				return rest(State::Backwards);
			}
		}
		if (there)
		{
			return 0;
		}
		const int to = (missing > 0) ? 1 : -1;
		if (to != way)
		{
			since_s = 0;
			pause_s = 0;
		}
		if (since_s > travel_s * 1.5)
		{
			now = State::NotReached;
			pause_s += elapsed_s;
			if (pause_s < AGAIN_S)
			{
				return 0;
			}
			since_s = travel_s; // the driver may have set the pump right in the meantime
			pause_s = 0;
		}
		const double deaf = DEAF_PART * travel_s + DEAF_S - deaf_s;
		if ((to > 0) && (deaf < SHORTEST_S))
		{
			now = State::NotReached; // it goes on as soon as the pressure changes, by the pump for example, or when a finger has turned the valve
			return 0;
		}
		way = to;
		before = smooth;
		run_s = std::clamp(std::abs(missing) * PART / learnt, SHORTEST_S, LONGEST_S);
		run_s = (to > 0) ? std::min(run_s, deaf) : run_s;
		return way;
	}
}
