// The box: an implement on the ISOBUS whose shape and valves are set on its own pages.
#pragma once
#include "settings.hpp"
#include "valves.hpp"

#include "agiso_implement/implement.hpp"

#include <map>

namespace box
{
	/// What the box needs of the thing that it runs on
	class Board
	{
	public:
		virtual ~Board() = default;
		virtual std::uint32_t serial() const = 0; ///< Another one on every board
		/// Bit 0 is the first. At once, it must not wait
		/// @returns whether they have done it. If not, nobody knows how the valves stand
		virtual bool relays(std::uint32_t on) = 0;
		virtual bool contact() = 0; ///< The switch for "lowered": whether its contact is closed
		virtual std::string kept() = 0; ///< The settings, empty if there are none
		virtual bool keep(const std::string &settings) = 0;
		/// The box begins anew after this update(), with the settings that were kept. All relays are off then
		virtual void restart() = 0;
	};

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
		void key(std::uint8_t number);
		void save();
		void show(const agiso::Inputs &in);
		void tell(std::uint16_t object, std::uint32_t value);
		void tell_visible(std::uint16_t object, bool visible);
		void tell_page();
		std::uint16_t note() const;

		Board &board;
		const std::optional<Settings> stored;
		const bool isSetUp;
		const Settings now;
		Settings draft; ///< What stands on the pages
		Valves valves;
		agiso::ImplementRuntime *runtime = nullptr;
		std::optional<std::size_t> tried; ///< The section whose number is held on the page for trying them
		std::optional<std::size_t> touched; ///< The one that a finger has just come down on
		bool stillHeld = false; ///< The terminal has just said so
		std::uint16_t page;
		bool notKept = false;
		bool relaysObey = true;
		float sinceShown_s = 0;
		std::map<std::uint16_t, std::uint32_t> shown; ///< What the terminal has got, by object
	};
}
