// Where the box's ways to the others meet: the ISOBUS cable, and the network cable to the tablet, which then needs no CAN adapter. What
// comes in on one way goes out on all others, as if everybody hung on the same cable. Who comes over the network is a guest here:
//   Door::Adapter  the task controller, whose setting is "Proemion": the Byte Command Protocol of Proemion's CANlink
//   Door::Screen   the screen that shows the implement's pages: the AOW link
// Both protocols are those of the gateway of SharpIsoTerm. guests.hpp has the sockets.
#pragma once
#include "isobus/hardware_integration/can_hardware_plugin.hpp"

#include "aow_link.h"
#include "proemion_link.h"

#include <atomic>
#include <condition_variable>
#include <cstdint>
#include <deque>
#include <functional>
#include <map>
#include <memory>
#include <mutex>
#include <string>
#include <thread>
#include <utility>
#include <vector>

namespace box
{
	class Crossing : public isobus::CANHardwarePlugin, private aow::link::Bus
	{
	public:
		enum class Door : std::uint8_t
		{
			Adapter,
			Screen
		};

		/// All in ms
		struct Times
		{
			std::uint32_t cable = 100; ///< So long the cable may take nothing. Then nobody hangs on it, and the others do not wait for it any more
			std::uint32_t again = 500; ///< After so long it is tried again
			std::uint32_t meet = 300; ///< So long after somebody came all tell their addresses anew
			std::uint32_t silent = 5000; ///< So long a task controller may say nothing. It says how it is every 2 s
		};

		/// @param[in] cable The way to the ISOBUS cable, or nothing
		Crossing(std::shared_ptr<isobus::CANHardwarePlugin> cable, const std::string &name, std::function<void(const std::string &)> log, const Times &times);
		Crossing(std::shared_ptr<isobus::CANHardwarePlugin> cable, const std::string &name, std::function<void(const std::string &)> log = nullptr);
		~Crossing() override;

		std::string get_name() const override { return "Crossing"; }
		bool get_is_valid() const override { return running; }
		void open() override;
		void close() override;
		bool read_frame(isobus::CANMessageFrame &frame) override;
		bool write_frame(const isobus::CANMessageFrame &frame) override;

		// All of these from one thread, but all_left() from any
		/// @param[in] guest A number that no other guest has, until dismissed() named it
		void came(Door door, int guest, const std::string &from);
		void said(int guest, const std::uint8_t *data, std::size_t size);
		/// Whether there is room for more of what the guest says. If not, it is to stay in its socket: then the guest gets slower by itself
		bool takes(int guest);
		void left(int guest, const std::string &why);
		void all_left(const std::string &why);
		/// Every few ms
		void update();
		/// @param[in] how Takes what is there for the guest, and returns how much of it has gone out
		void tell(int guest, const std::function<std::size_t(const char *, std::size_t)> &how);
		/// Who has to go now, each with the last words for him
		std::vector<std::pair<int, std::string>> dismissed();

	private:
		using Frame = aow::link::Frame;
		using Lock = std::unique_lock<std::mutex>;

		Write write(const Frame &frame) override;
		void drain(std::uint8_t) override {}

		void read_cable();
		void write_cable();
		bool cable_full() const;
		void for_cable(const isobus::CANMessageFrame &frame);
		void for_box(const isobus::CANMessageFrame &frame);
		void for_guests(const Frame &frame);
		void ask_when_due();
		std::string *owed(int guest);

		struct Guest
		{
			Door door;
			std::uint64_t heard;
		};

		const std::shared_ptr<isobus::CANHardwarePlugin> cable;
		const std::function<void(const std::string &)> log;
		const Times times;
		std::mutex lock; ///< Of all that follows
		std::condition_variable box_has, cable_has, cable_took;
		std::deque<isobus::CANMessageFrame> to_box, to_cable;
		aow::proemion::Server adapter;
		aow::link::Gateway screen;
		std::map<int, Guest> guests;
		bool deaf = false; ///< Nobody takes what is sent over the cable
		std::uint64_t try_at = 0; ///< When it is deaf
		std::uint64_t ask_at = 0; ///< 0: nobody has to ask
		std::atomic_bool running{ false };
		std::thread reader, writer;
	};
}
