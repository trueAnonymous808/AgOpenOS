// The metering shaft of a seeder or spreader: how fast it turns, and its motor.
#pragma once
#include "hardware.hpp"

#include <optional>

namespace box
{
	/// @details Nobody knows how strong a motor has to be driven for a speed: every one is different, it is another with a full hopper, and a
	/// hydraulic one does not turn at all before its valve is a third open. So it is driven as it was right the last time, and corrected by
	/// what the sensor at the shaft tells. From two speeds that were right it learns what lies between them.
	class Shaft
	{
	public:
		enum class Trouble
		{
			None,
			Still, ///< It was driven, and no impulse came. Without them nobody knows how fast it turns, so it stands
			TooSlow ///< It is driven as strong as it goes, and that is not enough
		};

		/// @param[in] most_rpm that it has to do
		Shaft(double impulses_of_a_turn, double most_rpm);
		/// It was driven so strong, 0 to 1, for so many turns a minute, and that much stronger for one more
		struct Line
		{
			double rpm, driven, slope;

			double at(double other_rpm) const { return driven + slope * (other_rpm - rpm); }
		};
		void knows(const Line &line) { right = line; }
		const std::optional<Line> &known() const { return right; }

		/// @param[in] wanted_rpm 0: it has to stand
		/// @returns how strong to drive it, 0 to 1
		float update(double wanted_rpm, const std::optional<Impulses> &felt, double elapsed_s);

		/// What was wrong is forgotten: it tries again
		void again() { wrong = Trouble::None; }
		Trouble trouble() const { return wrong; }
		double rpm() const { return hz * 60 / impulses; }
		/// All turns since the beginning
		double turned() const { return all / impulses; }
		bool stands() const { return quiet_s > STANDS_S; }

		static constexpr double STANDS_S = 1.0;

	private:
		void feel(const Impulses &felt, double elapsed_s);
		double guess(double its_rpm) const;

		const double impulses, most;
		Trouble wrong = Trouble::None;
		std::optional<Impulses> last, from; ///< The newest impulse, and the one that the speed is measured from
		double hz = 0, all = 0;
		double quiet_s = STANDS_S * 2; ///< Since the last impulse
		double driven = 0, aim = 0;
		double expected = 0; ///< The turns a minute that a sound motor would have reached by now
		double slope; ///< How much stronger for one turn a minute more
		std::optional<Line> right; ///< The last time that it was right
		bool turns = false; ///< Since it is driven an impulse has come
		double began = 0; ///< So strong it was driven when the first impulse came
		double steady_s = 0, full_s = 0;
	};
}
