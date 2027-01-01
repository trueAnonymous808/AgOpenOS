#include "shaft.hpp"

#include <algorithm>
#include <cmath>

namespace box
{
	namespace
	{
		constexpr std::uint32_t WINDOW_US = 100000; ///< It is not measured over less: the impulses of a shaft do not come quite evenly
		constexpr double SMOOTH_S = 0.15;
		constexpr double MOTOR_S = 0.4; ///< That a sound motor needs to get to its speed
		constexpr double CORRECTS_S = 1.5;
		constexpr double CLOSE = 0.03;
		constexpr double STEADY_S = 1.5;
		constexpr double DEAF_S = 1.5; ///< So long it is driven without an impulse
		constexpr double WAITS_S = 0.6; ///< After that it is driven stronger and stronger until one comes
		constexpr double STRONGER = 0.25; ///< In a second
		constexpr double WEAK_S = 3;
	}

	Shaft::Shaft(double impulses_of_a_turn, double most_rpm) :
	  impulses(impulses_of_a_turn),
	  most(most_rpm),
	  slope(1 / most_rpm)
	{
	}

	void Shaft::feel(const Impulses &felt, double elapsed_s)
	{
		quiet_s += elapsed_s;
		if (!last.has_value())
		{
			last = felt;
			return;
		}
		if (const std::uint32_t came = felt.count - last->count)
		{
			all += came;
			quiet_s = 0;
			began = turns ? began : driven;
			turns = true;
			last = felt;
			if (!from.has_value())
			{
				from = felt;
				return;
			}
			const std::uint32_t us = felt.last_us - from->last_us;
			if (us >= WINDOW_US)
			{
				const double now_hz = (felt.count - from->count) * 1e6 / us;
				hz = (hz > 0) ? hz + (now_hz - hz) * std::min(1.0, us / 1e6 / SMOOTH_S) : now_hz;
				from = felt;
			}
		}
		else if (quiet_s * hz > 1.5)
		{
			hz = 1 / quiet_s; // no faster than that, or one would have come
			if (quiet_s > STANDS_S)
			{
				hz = 0;
				from.reset();
			}
		}
	}

	/// How much stronger for one turn a minute more, after one speed alone. A motor that begins to turn late needs little from there on, and
	/// one that turns at once needs the same for every turn. At its strongest it does the most, so it can not need more than that
	double Shaft::guess(double its_rpm) const
	{
		return std::clamp((driven - 0.7 * began) / its_rpm, 0.2 / most, 1 / most);
	}

	float Shaft::update(double wanted_rpm, const std::optional<Impulses> &felt, double elapsed_s)
	{
		if (felt.has_value())
		{
			feel(*felt, elapsed_s);
		}
		if ((wanted_rpm <= 0) || !felt.has_value() || (Trouble::Still == wrong))
		{
			driven = 0;
			aim = 0;
			return 0;
		}
		if (aim <= 0)
		{
			// Nobody knows what it needs the first time: rather too little, and then stronger
			slope = right.has_value() ? right->slope : 1 / most;
			driven = right.has_value() ? right->at(wanted_rpm) : slope * wanted_rpm / 4;
			expected = rpm();
			turns = false;
			quiet_s = 0;
			steady_s = 0;
			full_s = 0;
		}
		else
		{
			driven += slope * (wanted_rpm - aim);
		}
		aim = wanted_rpm;
		expected += (aim - expected) * std::min(1.0, elapsed_s / MOTOR_S);
		const double between_s = 60 / (aim * impulses);
		const bool deaf = quiet_s > std::max(DEAF_S, 4 * between_s);
		const bool waits = quiet_s > std::max(WAITS_S, 2 * between_s);
		if (right.has_value() ? (!turns && waits) : (!turns || waits))
		{
			driven += STRONGER * elapsed_s;
		}
		else if ((hz > 0) && (quiet_s < std::max(0.3, 2 * between_s))) // if its sensor fails it must not go faster and faster
		{
			slope = right.has_value() ? slope : guess(rpm());
			driven += slope * (expected - rpm()) * elapsed_s / std::max(CORRECTS_S, 3 * between_s);
		}
		driven = std::clamp(driven, 0.0, 1.0);
		full_s = (driven >= 1) ? full_s + elapsed_s : 0;
		if (deaf && (turns || right.has_value() || (full_s > WAITS_S)))
		{
			wrong = Trouble::Still;
			right.reset(); // perhaps it needs more today: the next time it tries all of it
			driven = 0;
			aim = 0;
			return 0;
		}
		const double missing = aim - rpm();
		wrong = ((full_s > WEAK_S) && (missing > 2 * CLOSE * aim)) ? Trouble::TooSlow : Trouble::None;
		steady_s = (std::abs(missing) < CLOSE * aim) ? steady_s + elapsed_s : 0;
		if ((steady_s > STEADY_S) && (driven < 1))
		{
			if (!right.has_value())
			{
				slope = guess(aim);
				right = { aim, driven, slope };
			}
			else if (std::abs(aim - right->rpm) > 0.15 * most)
			{
				slope = std::clamp((driven - right->driven) / (aim - right->rpm), 0.2 / most, 1 / most);
				right = { aim, driven, slope };
			}
			else
			{
				right->driven = driven - right->slope * (aim - right->rpm); // it is another with a full hopper, and with cold oil
			}
		}
		return static_cast<float>(driven);
	}
}
