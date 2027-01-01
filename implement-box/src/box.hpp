// The box: an implement on the ISOBUS whose shape and valves are set on its own pages.
#pragma once
#include "dose.hpp"
#include "grains.hpp"
#include "hardware.hpp"
#include "settings.hpp"
#include "valves.hpp"
#include "wire.hpp"

#include "agiso_implement/implement.hpp"

#include <map>

namespace box
{
	class Box : public agiso::Implement
	{
	public:
		explicit Box(Board &board);

		agiso::Identity identity() const override;
		agiso::Capabilities capabilities() const override;
		void enter_safe_state(agiso::SafeReason reason) override;
		void tick(const agiso::Inputs &in) override;
		agiso::Geometry geometry() const override;
		bool read_work_switch() override;

		void on_start(agiso::ImplementRuntime &runtime) override;
		std::vector<std::string> languages() const override;
		agiso::ObjectPool object_pool(const std::string &language) const override;
		void on_vt_connected() override;
		void on_vt_event(const agiso::VtEvent &event) override;

		const Settings &settings() const { return now; }
		/// Whether somebody has set it up. Before that nothing opens: it does not know what hangs on its relays
		bool ready() const { return isSetUp; }

	private:
		/// @param[in] on Those of all boards, the first one is bit 0
		/// @returns whether they have done it
		bool relays(std::uint32_t on);
		std::size_t relays_there() const;
		void notice(std::size_t relay, bool on, Fault fault);
		/// The worst that is wrong with the valve of a section, or with the main valve
		Fault fault(std::size_t section) const;
		Fault fault_of_regulator() const;
		/// The bits of the motor of the regulating valve
		std::uint32_t turning(int way) const;
		void key(std::uint8_t number);
		/// Whether there is a key for that on the page for trying the valves
		bool to_try(std::size_t number) const;
		void save();
		/// Whether the box holds the kilograms for a hectare, of seed or fertiliser
		bool grains_too() const { return (Holds::Shaft == now.holds()) || (Holds::Gate == now.holds()); }
		/// What is right at once when it is typed in, or learnt, and the work goes on
		bool keep(const Settings &changed);
		void weigh();
		/// What the driver has to know about the dose, or NOTHING
		std::uint16_t word_of_dose() const;
		void show(const agiso::Inputs &in);
		void fill(std::uint16_t which, const agiso::Inputs &in);
		template<typename Send>
		void tell(std::uint16_t object, std::uint32_t value, Send send);
		void tell(std::uint16_t object, std::uint32_t value);
		void tell_field(std::size_t number);
		void tell_pressure();
		void tell_grains();
		void tell_speeds(const Dose::Speeds &speeds, std::optional<float> speed_kmh);
		void tell_visible(std::uint16_t object, bool visible);
		void tell_page();
		std::uint16_t note() const;

		Board &board;
		const std::optional<Settings> stored;
		const bool isSetUp;
		Settings now; ///< Only the dose, and what was weighed or learnt for it, change before it begins anew
		Settings draft; ///< What stands on the pages
		Valves valves;
		Dose dose;
		Grains grains;
		Ear ear{ ANSWER };
		Panels others; ///< The boards after this one
		Faults faults;
		agiso::ImplementRuntime *runtime = nullptr;
		std::optional<std::size_t> tried; ///< The section whose number is held on the page for trying them, or one of the two below
		std::optional<std::size_t> touched; ///< The one that a finger has just come down on
		bool stillHeld = false; ///< The terminal has just said so
		std::uint16_t page;
		bool notKept = false;
		bool relaysObey = true;
		bool worked = false; ///< In the last tick
		float sinceShown_s = 0, sinceTold_s = 0;
		Unanswered unanswered;
		int room = 0; ///< So much may still be told, before the terminal has answered
		std::map<std::uint16_t, std::uint32_t> shown; ///< What the terminal has got, by object
	};
}
