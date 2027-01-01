#include "turning.hpp"

#include <algorithm>
#include <cmath>

namespace box
{
	namespace
	{
		constexpr double SHORTEST_S = Turning::SHORTEST_S, LONGEST_S = 1.0;
		constexpr double PART = 0.7; ///< Of the way that it thinks right: rather twice than too far
		constexpr double AGAIN_S = 10;
		constexpr int WRONG = 4;
		/// So much of its way for more, and so long for the play of its spindle, it goes without any answer of the sensor. If that is
		/// clogged, or the pump stands, nobody knows how high the pressure is or will be: it must not go on to the end
		constexpr double DEAF_PART = 0.15, DEAF_S = 0.3;
	}

	Turning::Turning(const Way &way) :
	  its(way),
	  learnt(way.learnt)
	{
	}

	bool Turning::there(double aim, double is) const
	{
		return std::abs(aim - is) <= std::max(its.close * aim, its.step);
	}

	void Turning::rest(double so_long_s)
	{
		wrongs = Trouble::None;
		run_s = 0;
		wait_s = so_long_s;
		ran_s = 0;
		since_s = 0;
	}

	int Turning::by_hand(int to, double elapsed_s)
	{
		wrong = 0;
		deaf_s = 0;
		rest();
		if (0 != to)
		{
			pause_s = ((0 != hand) && (to != hand)) ? its.follows_s : std::max(0.0, pause_s - elapsed_s);
			hand = to;
		}
		return (pause_s > 0) ? 0 : to;
	}

	int Turning::update(double aim, double is, double elapsed_s)
	{
		if (Trouble::Backwards == wrongs)
		{
			return 0; // until somebody has looked at it: with its wires like this it would go on to the end
		}
		const double missing = aim - is;
		const bool isThere = there(aim, is);
		if (isThere)
		{
			since_s = 0;
			pause_s = 0;
			wrongs = Trouble::None;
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
			wait_s = its.follows_s;
			return 0;
		}
		if (wait_s > 0)
		{
			wait_s -= elapsed_s;
			return 0;
		}
		if (ran_s > 0)
		{
			const double came = (is - before) * way / ran_s;
			const double most_of_it = its.range * 4 / its.travel_s;
			if (came > 0)
			{
				learnt = std::clamp((learnt + came) / 2, most_of_it / 200, most_of_it);
				wrong = 0;
			}
			else if (came * ran_s < -std::max(its.close * aim, its.step))
			{
				wrong++;
			}
			ran_s = 0;
			if (wrong >= WRONG)
			{
				rest();
				wrongs = Trouble::Backwards;
				return 0;
			}
		}
		if (isThere)
		{
			return 0;
		}
		const int to = (missing > 0) ? 1 : -1;
		if (to != way)
		{
			since_s = 0;
			pause_s = 0;
		}
		if (since_s > its.travel_s * 1.5)
		{
			wrongs = Trouble::NotReached;
			pause_s += elapsed_s;
			if (pause_s < AGAIN_S)
			{
				return 0;
			}
			since_s = its.travel_s; // the driver may have set the pump right in the meantime
			pause_s = 0;
		}
		const double deaf = DEAF_PART * its.travel_s + DEAF_S - deaf_s;
		if ((to > 0) && (deaf < SHORTEST_S))
		{
			wrongs = Trouble::NotReached; // it goes on as soon as the sensor feels something, the pump for example, or when a finger has turned it
			return 0;
		}
		way = to;
		before = is;
		run_s = std::clamp(std::abs(missing) * PART / learnt, SHORTEST_S, LONGEST_S);
		run_s = (to > 0) ? std::min(run_s, deaf) : run_s;
		return way;
	}
}
