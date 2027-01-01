// A motor that somebody has to turn to and fro until something that can be measured is right.
#pragma once

namespace box
{
	/// @details It tells nobody where it stands, and how much a second of it changes is different on every machine, and at every place
	/// of its way: it runs for a moment, waits until what is measured has followed, and learns from that how long the next moment has to be.
	class Turning
	{
	public:
		enum class Trouble
		{
			None,
			NotReached, ///< It is at its end, and it is still not enough. Or too much. Or the sensor does not feel what it does
			Backwards ///< More is less: its two wires are the wrong way round
		};

		struct Way
		{
			double range; ///< The most that can be measured
			double travel_s; ///< From one end to the other
			double learnt; ///< How much a second of it changes, to begin with
			double follows_s; ///< From the motor to what the sensor says of it
			double close; ///< So near is right: a part of what it has to be
			double step; ///< And it can not do less than that
		};

		static constexpr double SHORTEST_S = 0.06; ///< A motor does not move at all in less

		explicit Turning(const Way &way);

		/// @returns what the motor has to do: 1 for more, -1 for less, 0 to stand still
		int update(double aim, double is, double elapsed_s);
		/// A finger turns it. It never turns round without a pause, and what was wrong before is forgotten
		int by_hand(int to, double elapsed_s);
		/// It stands still, and so long it waits before it turns again
		void rest(double so_long_s);
		void rest() { rest(its.follows_s); }
		/// What is measured has changed: the sensor is alive
		void feels() { deaf_s = 0; }

		Trouble trouble() const { return wrongs; }

		bool there(double aim, double is) const;

	private:
		const Way its;
		Trouble wrongs = Trouble::None;
		int way = 0; ///< In which it runs, or ran last
		double run_s = 0, wait_s = 0; ///< So long it still runs, and then waits
		double ran_s = 0, before = 0; ///< So long it ran this time, and what was measured before that
		double learnt;
		double since_s = 0; ///< So long it ran in the same way without getting there
		double deaf_s = 0; ///< So long it ran for more since the sensor felt something
		double pause_s = 0;
		int wrong = 0; ///< So many times one after the other it went the other way
		int hand = 0;
	};
}
