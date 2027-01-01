// The litres for a hectare, held by the pressure behind the regulating valve. One dose, which the driver types in: no maps.
#pragma once
#include "settings.hpp"

#include <cmath>
#include <optional>

namespace box
{
	/// @details A nozzle gives litres with the square root of its pressure. So the pressure tells the dose however many sections are open,
	/// and nobody has to count them. What a nozzle gives at one pressure the driver measures with a jug, or reads from its table.
	/// The valve tells nobody where it stands, and how much a second of its motor changes is different on every sprayer, and at every place
	/// of the valve: it runs for a moment, waits until the pressure has followed, and learns from that how long the next moment has to be.
	class Dose
	{
	public:
		enum class State
		{
			Off, ///< The driver holds the dose
			Resting, ///< Nothing is sprayed now: the valve stays where it is, so that the dose is right when it goes on
			Holding,
			Faster, ///< The nozzles would need less pressure than they bear: it holds the least, and that is too much for this speed
			Slower, ///< The same with the most
			NoSensor, ///< Torn wire, short circuit, or no speed: the valve stays where it is
			NotReached, ///< The valve is at its end, and it is still not enough. Or too much. Or the sensor does not feel what the valve does
			Backwards ///< More is less: the two wires of the motor are the wrong way round
		};

		explicit Dose(const Settings &settings);

		/// @param[in] spraying Whether any section is open now, and all of them have come to rest
		/// @param[in] sensor_ma What comes from the sensor, 4 to 20 mA. Nothing if the board can not measure
		/// @returns what the motor of the valve has to do: 1 for more pressure, -1 for less, 0 to stand still
		int update(std::int32_t litres_ha, std::optional<float> speed_kmh, bool spraying, std::optional<float> sensor_ma, double elapsed_s);

		/// A finger turns the valve. It never turns round without a pause, and what was wrong before is forgotten
		/// @param[in] to 1 for more pressure, -1 for less, 0 when the finger is gone
		/// @returns what the motor has to do
		int by_hand(int to, double elapsed_s);

		State state() const { return now; }
		/// Between these the nozzles can give a dose with a pressure that they bear
		struct Speeds
		{
			float slowest_kmh, fastest_kmh;

			/// Where a speed stands among them: 0 is the slowest, or slower, and 1 the fastest, or faster
			float part(std::optional<float> speed_kmh) const;
		};
		Speeds speeds(std::int32_t litres_ha) const;

		/// Nothing if the sensor does not answer
		std::optional<float> bar() const { return pressure; }
		/// The litres for a hectare at this moment
		std::optional<float> litres_ha() const { return litres; }

	private:
		int rest(State why);
		/// @param[in] root of the pressure
		/// @returns the litres for a hectare at 1 km/h. At twice the speed it is half of that
		double gives(double root) const { return nozzle * root / std::sqrt(nozzleAt_bar) * 600 / spacing_m; }

		const bool mine; ///< Whether the box holds the dose at all
		const double range_bar, nozzle, nozzleAt_bar, spacing_m, most_bar, least_bar, travel_s, begins_s;
		State now;
		std::optional<float> pressure, litres;
		double smooth = 0; ///< The square root of the pressure, without its trembling
		bool measured = false;
		int way = 0; ///< In which the motor runs, or ran last
		double run_s = 0, wait_s = 0; ///< So long it still runs, and then waits
		double ran_s = 0, before = 0; ///< So long it ran this time, and the root of the pressure before that
		double learnt; ///< How much the root changes in a second of the motor
		double since_s = 0; ///< So long it ran in the same way without getting there
		double felt_bar = 0, deaf_s = 0; ///< The pressure when it last changed, and so long the motor ran for more since then
		int wrong = 0; ///< So many times one after the other the pressure went the other way
		double pause_s = 0;
		bool sprayed = false;
		int hand = 0;
	};
}
