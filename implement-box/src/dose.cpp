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
		constexpr double LEAST_KMH = 1.0;
		constexpr double CHANGED_BAR = 0.05, CHANGED_PART = 0.005; ///< What counts as an answer: in bar, and as a part of the sensor's range
	}

	Dose::Dose(const Settings &settings) :
	  mine(Holds::Pressure == settings.holds()),
	  range_bar(settings[Field::SensorRange]),
	  nozzle(settings[Field::NozzleGives] / 100.0),
	  nozzleAt_bar(settings[Field::NozzleAt] / 10.0),
	  spacing_m(settings[Field::NozzleSpacing] / 100.0),
	  // Never more than the sensor can tell: the valve would go on closing for a pressure that nobody ever reads
	  most_bar(std::min(settings[Field::PressureMost] / 10.0, range_bar * 0.95)),
	  least_bar(std::min(settings[Field::PressureLeast] / 10.0, most_bar)),
	  begins_s(std::max(BEGINS_S, (0 != settings[Field::Motor]) ? settings[Field::Travel] / 10.0 : 0.0)),
	  now(mine ? State::Resting : State::Off),
	  motor({ std::sqrt(range_bar), settings[Field::RegulatorTravel] / 10.0, std::sqrt(nozzleAt_bar) * 20 / settings[Field::RegulatorTravel], FOLLOWS_S, CLOSE, 0 })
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
		motor.rest();
		return 0;
	}

	int Dose::by_hand(int to, double elapsed_s)
	{
		if (!mine)
		{
			return 0;
		}
		now = State::Resting;
		return motor.by_hand(to, elapsed_s);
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
				motor.feels();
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
			motor.rest(begins_s);
		}

		const double wanted = litres_ha * speed / gives(1);
		const double least = std::sqrt(least_bar), most = std::sqrt(most_bar), aim = std::clamp(wanted, least, most);
		const int way = motor.update(aim, smooth, elapsed_s);
		switch (motor.trouble())
		{
			case Turning::Trouble::Backwards:
				now = State::Backwards;
				break;
			case Turning::Trouble::NotReached:
				now = State::NotReached;
				break;
			default:
				now = (wanted < least * (1 - CLOSE)) ? State::Faster : ((wanted > most * (1 + CLOSE)) ? State::Slower : State::Holding);
				break;
		}
		return way;
	}
}
