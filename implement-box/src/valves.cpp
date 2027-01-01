#include "valves.hpp"

#include <algorithm>

namespace box
{
	namespace
	{
		constexpr double PAUSE_S = 0.2; // before a motor is turned round: the relay that was on has let go by then
	}

	Valves::Valves(const Settings &settings) :
	  count(settings.sections()),
	  motors(0 != settings[Field::Motor]),
	  mainValve(0 != settings[Field::MainValve]),
	  travel_s(settings[Field::Travel] / 10.0),
	  regulator(settings.regulator()),
	  motor(motors ? count : 0)
	{
		shut();
	}

	std::uint32_t Valves::shut()
	{
		for (Motor &m : motor)
		{
			// Where it stood before the power came, nobody knows: it shuts all the way
			m.left_s = (m.open || (0 == m.left_s)) ? travel_s : m.left_s;
			m.pause_s = PAUSE_S;
			m.open = false;
		}
		return 0;
	}

	std::uint32_t Valves::update(const std::vector<bool> &open, double elapsed_s)
	{
		for (std::size_t i = 0; i < motor.size(); i++)
		{
			Motor &m = motor[i];
			const bool wanted = (i < open.size()) && open[i];
			if (wanted != m.open)
			{
				m = { wanted, PAUSE_S, travel_s };
			}
			else if (m.pause_s > 0)
			{
				m.pause_s = std::max(0.0, m.pause_s - elapsed_s);
			}
			else
			{
				m.left_s = std::max(0.0, m.left_s - elapsed_s);
			}
		}
		return relays(open);
	}

	std::uint32_t Valves::relays(const std::vector<bool> &open) const
	{
		std::uint32_t on = 0;
		bool any = false;
		for (std::size_t i = 0; i < count; i++)
		{
			const bool wanted = (i < open.size()) && open[i];
			any = any || wanted;
			if (!motors)
			{
				on |= wanted ? (1U << i) : 0U;
			}
			else if ((0 == motor[i].pause_s) && (motor[i].left_s > 0))
			{
				on |= 1U << (2 * i + (motor[i].open ? 0 : 1));
			}
		}
		return on | ((mainValve && any) ? (1U << (count * (motors ? 2 : 1))) : 0U);
	}

	std::uint32_t Valves::alone() const
	{
		std::uint32_t on = 0;
		for (std::size_t i = 0; i < motor.size(); i++)
		{
			on |= 1U << (2 * i + 1);
		}
		return on;
	}

	std::pair<std::size_t, std::size_t> Valves::sections(std::size_t relay) const
	{
		const std::size_t each = motors ? 2 : 1, first = relay / each;
		if (first < count)
		{
			return { first, first + 1 };
		}
		return { 0, (mainValve && (count * each == relay)) ? count : 0 };
	}

	bool Valves::moving() const
	{
		return std::any_of(motor.begin(), motor.end(), [](const Motor &m) { return m.left_s > 0; });
	}
}
