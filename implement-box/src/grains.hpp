// The kilograms for a hectare, of seed or fertiliser. One amount, which the driver types in: no maps.
#pragma once
#include "dose.hpp"
#include "shaft.hpp"
#include "turning.hpp"

#include <vector>

namespace box
{
	/// @details Nobody can measure grains while they fall. But a metering shaft gives the same with every turn, and a gate the same in every
	/// minute at the same opening. What that is, is weighed: it gives for a while on a standing machine, the driver catches it in a bucket and
	/// types in the kilograms.
	class Grains
	{
	public:
		using State = Dose::State;

		struct Felt
		{
			std::optional<Impulses> shaft;
			std::optional<float> gate_v;
		};

		struct Orders
		{
			float shaft = 0; ///< How strong the motor of the shaft is driven, 0 to 1
			int gate = 0; ///< What the motor of the gate has to do: 1 to open it, -1 to shut it
			bool open = false; ///< While it is weighed: whether the sections have to be open
		};

		/// @param[in] settings It goes by what is in them now: what was weighed is right at once. All else begins with the next one
		explicit Grains(const Settings &settings);

		/// @param[in] open The sections that are open. Empty while the machine does not work
		Orders update(std::optional<float> speed_kmh, const std::vector<bool> &open, const Felt &felt, double elapsed_s);

		/// It begins to give for as long as it is set to, on a standing machine
		void begin_weighing();
		/// Instead of update() while it gives for that. If that is not called any more, it has ended too
		Orders weigh(const Felt &felt, double elapsed_s);
		bool weighing() const { return Weighing::None != step; }
		/// So many turns, or seconds, it gave so far, or the last time
		double gave() const { return given; }
		/// What fell into the bucket meanwhile: what a turn gives, or the gate at this opening, is set after it
		/// @returns whether it could be
		bool weighed(Settings &into) const;
		/// @returns whether it has learnt anew how strong the motor of the shaft has to be driven, and that is set then
		bool learnt(Settings &into) const;

		/// A finger moves the gate: 1 to open it, -1 to shut it, 0 when the finger is gone
		int by_hand(int to, const Felt &felt, double elapsed_s);

		State state() const { return now; }
		/// What was wrong is forgotten: it tries again
		void again();
		/// Between these the shaft or the gate can give the amount
		Dose::Speeds speeds() const;
		/// The kilograms for a hectare at this moment
		std::optional<float> kg_ha() const { return amount; }
		float rpm() const { return static_cast<float>(shaft.rpm()); }
		/// How far the gate is open, 0 to 1. Nothing if its sensor does not answer
		std::optional<float> gate() const { return opening; }

		/// Whether that can be from a sensor that is joined as it should be, wherever its two ends are
		static bool answers(std::optional<float> gate_v);

	private:
		enum class Weighing
		{
			None,
			Sets, ///< The gate goes to its place
			Gives,
			Ends ///< The shaft runs out, or the gate shuts
		};

		void feel(const Felt &felt, double elapsed_s);
		bool known() const; ///< Whether it was weighed
		double width_m(const std::vector<bool> &open) const; ///< That the shaft or the gate has to give for
		double kg_min(double opening) const;
		double opening_for(double kg_min) const;
		double curve() const;
		int shut(double elapsed_s); ///< @returns what the motor of the gate has to do while nothing shall come
		int set(double aim, double elapsed_s); ///< The same for an opening

		const Settings &settings;
		const Holds holds;
		State now;
		Shaft shaft;
		Turning motor;
		std::optional<float> amount, opening;
		double felt_gate = -1;
		double blind_s = 0; ///< So long the gate was shut without its sensor
		Weighing step = Weighing::None;
		double given = 0, began = 0, there_s = 0;
		bool counts = false; ///< What comes now is for the bucket
		double weighedAt = 0; ///< How far the gate was open
	};
}
