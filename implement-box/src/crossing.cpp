#include "crossing.hpp"

#include <algorithm>
#include <chrono>
#include <cstring>

#ifdef ESP_PLATFORM
#include "esp_pthread.h"
#endif

namespace box
{
	namespace
	{
		constexpr std::size_t MOST = 128; ///< Frames that wait for the box, or for the cable: 70 ms of a full bus
		constexpr std::size_t OWED = 16384; ///< Bytes that wait for a guest: one that takes nothing for half a second or more

		std::uint64_t now_ms()
		{
			return static_cast<std::uint64_t>(std::chrono::duration_cast<std::chrono::milliseconds>(std::chrono::steady_clock::now().time_since_epoch()).count());
		}

		void rest(std::uint32_t ms)
		{
			std::this_thread::sleep_for(std::chrono::milliseconds(ms));
		}

		aow::link::Frame theirs(const isobus::CANMessageFrame &frame)
		{
			aow::link::Frame it;
			it.extended = frame.isExtendedFrame;
			it.id = frame.identifier;
			it.timeUs = static_cast<std::uint32_t>(now_ms() * 1000);
			it.len = std::min<std::uint8_t>(frame.dataLength, 8);
			std::memcpy(it.data, frame.data, it.len);
			return it;
		}

		isobus::CANMessageFrame ours(const aow::link::Frame &frame)
		{
			isobus::CANMessageFrame it = {};
			it.isExtendedFrame = frame.extended;
			it.identifier = frame.id;
			it.dataLength = frame.len;
			std::memcpy(it.data, frame.data, frame.len);
			return it;
		}

		template<class Work>
		std::thread small(const char *name, Work work)
		{
#ifdef ESP_PLATFORM
			// The threads of the library need more than these two
			esp_pthread_cfg_t config = esp_pthread_get_default_config();
			config.stack_size = 6144;
			config.thread_name = name;
			ESP_ERROR_CHECK(esp_pthread_set_cfg(&config));
			std::thread thread(work);
			config = esp_pthread_get_default_config();
			ESP_ERROR_CHECK(esp_pthread_set_cfg(&config));
			return thread;
#else
			(void)name;
			return std::thread(work);
#endif
		}

		std::vector<aow::link::Channel> channels()
		{
			// Whether anybody hangs on the ISOBUS cable is no fault here
			aow::link::Channel one;
			one.name = "isobus";
			one.bitrate = 250000;
			one.state = aow::link::ErrorActive;
			return { one };
		}
	}

	Crossing::Crossing(std::shared_ptr<isobus::CANHardwarePlugin> cableToUse, const std::string &name, std::function<void(const std::string &)> logToUse, const Times &timesToUse) :
	  cable(std::move(cableToUse)), log(logToUse ? std::move(logToUse) : [](const std::string &) {}), times(timesToUse), adapter(name, channels(), *this, log, 3), screen(name, channels(), *this, log)
	{
		adapter.onFrame([this](const Frame &frame) { screen.fromBus(frame); });
		screen.onFrame([this](const Frame &frame) { adapter.fromBus(frame); });
	}

	Crossing::Crossing(std::shared_ptr<isobus::CANHardwarePlugin> cableToUse, const std::string &name, std::function<void(const std::string &)> logToUse) :
	  Crossing(std::move(cableToUse), name, std::move(logToUse), Times())
	{
	}

	Crossing::~Crossing()
	{
		close();
	}

	void Crossing::open()
	{
		if (running)
		{
			return;
		}
		if (cable)
		{
			cable->open();
			if (!cable->get_is_valid())
			{
				return;
			}
		}
		running = true;
		if (cable)
		{
			reader = small("from cable", [this]() { read_cable(); });
			writer = small("to cable", [this]() { write_cable(); });
		}
	}

	void Crossing::close()
	{
		if (!running.exchange(false))
		{
			return;
		}
		box_has.notify_all();
		cable_has.notify_all();
		cable_took.notify_all();
		if (cable)
		{
			reader.join();
			writer.join();
			cable->close();
		}
	}

	bool Crossing::read_frame(isobus::CANMessageFrame &frame)
	{
		Lock mine(lock);
		if (!box_has.wait_for(mine, std::chrono::milliseconds(100), [this]() { return !to_box.empty() || !running; }) || to_box.empty())
		{
			return false;
		}
		frame = to_box.front();
		to_box.pop_front();
		return true;
	}

	bool Crossing::write_frame(const isobus::CANMessageFrame &frame)
	{
		Lock mine(lock);
		if (!cable_took.wait_for(mine, std::chrono::milliseconds(100), [this]() { return !cable_full() || !running; }) || !running)
		{
			return false; // the library keeps it
		}
		for_cable(frame);
		for_guests(theirs(frame));
		return true;
	}

	bool Crossing::cable_full() const
	{
		return cable && !deaf && (to_cable.size() >= MOST);
	}

	void Crossing::for_cable(const isobus::CANMessageFrame &frame)
	{
		// What nobody took must not come later, when somebody is there again: an order to open a valve would be an old one
		if (cable && (!deaf || (to_cable.empty() && (now_ms() >= try_at))))
		{
			to_cable.push_back(frame);
			cable_has.notify_one();
		}
	}

	void Crossing::for_box(const isobus::CANMessageFrame &frame)
	{
		to_box.push_back(frame);
		box_has.notify_one();
	}

	void Crossing::for_guests(const Frame &frame)
	{
		adapter.fromBus(frame);
		screen.fromBus(frame);
		for (const auto &guest : guests)
		{
			const std::string *waits = owed(guest.first);
			if ((nullptr != waits) && (waits->size() > OWED))
			{
				(Door::Adapter == guest.second.door) ? adapter.lost(guest.first, "takes nothing") : screen.lost(guest.first, "takes nothing");
			}
		}
	}

	aow::link::Bus::Write Crossing::write(const Frame &frame)
	{
		if (cable_full() || (to_box.size() >= MOST))
		{
			return Write::Full;
		}
		for_cable(ours(frame));
		for_box(ours(frame));
		return Write::Sent;
	}

	void Crossing::read_cable()
	{
		while (running)
		{
			isobus::CANMessageFrame frame = {};
			if (!cable->get_is_valid())
			{
				rest(50);
				continue;
			}
			if (!cable->read_frame(frame))
			{
				rest(1);
				continue;
			}
			Lock mine(lock);
			while (running && (to_box.size() >= MOST))
			{
				mine.unlock();
				rest(1);
				mine.lock();
			}
			try_at = 0; // somebody is there
			for_box(frame);
			for_guests(theirs(frame));
		}
	}

	void Crossing::write_cable()
	{
		Lock mine(lock);
		while (running)
		{
			ask_when_due();
			if (to_cable.empty())
			{
				cable_has.wait_for(mine, std::chrono::milliseconds(100));
				continue;
			}
			const isobus::CANMessageFrame frame = to_cable.front();
			const bool once = deaf;
			mine.unlock();
			const std::uint64_t begun = now_ms();
			bool sent = cable->get_is_valid() && cable->write_frame(frame);
			while (!sent && !once && running && (now_ms() - begun < times.cable))
			{
				rest(1);
				sent = cable->get_is_valid() && cable->write_frame(frame);
			}
			mine.lock();
			if (sent)
			{
				to_cable.pop_front();
				if (deaf)
				{
					deaf = false;
					ask_at = now_ms();
					log("The ISOBUS cable takes frames again");
				}
			}
			else
			{
				to_cable.clear();
				try_at = now_ms() + times.again;
				if (!deaf)
				{
					deaf = true;
					log("Nobody takes a frame from the ISOBUS cable");
				}
			}
			cable_took.notify_all();
		}
	}

	void Crossing::ask_when_due()
	{
		if ((0 == ask_at) || (now_ms() < ask_at))
		{
			return;
		}
		ask_at = 0;
		// A request for the claimed addresses, to all, from one who has none (ISO 11783-5): so those who were already there get to know each other
		Frame ask;
		ask.extended = true;
		ask.id = 0x18EAFFFE;
		ask.len = 3;
		ask.data[1] = 0xEE;
		for_cable(ours(ask));
		for_box(ours(ask));
		for_guests(ask);
	}

	std::string *Crossing::owed(int guest)
	{
		std::string *it = adapter.output(guest);
		return (nullptr != it) ? it : screen.output(guest);
	}

	void Crossing::came(Door door, int guest, const std::string &from)
	{
		const Lock mine(lock);
		const std::uint64_t now = now_ms();
		guests[guest] = { door, now };
		(Door::Adapter == door) ? adapter.accepted(guest, from, now) : screen.accepted(guest, from, now);
		ask_at = now + times.meet;
	}

	void Crossing::said(int guest, const std::uint8_t *data, std::size_t size)
	{
		const Lock mine(lock);
		const auto it = guests.find(guest);
		if (guests.end() != it)
		{
			it->second.heard = now_ms();
			(Door::Adapter == it->second.door) ? adapter.received(guest, data, size, it->second.heard) : screen.received(guest, data, size, it->second.heard);
		}
	}

	bool Crossing::takes(int guest)
	{
		const Lock mine(lock);
		const auto it = guests.find(guest);
		if (guests.end() == it)
		{
			return true;
		}
		if ((Door::Adapter == it->second.door) ? adapter.txPending() : screen.txPending())
		{
			return false;
		}
		// The task controller sends the screen its own pages, too, and that as fast as the network goes. The board has not the memory for them
		for (const auto &other : guests)
		{
			const std::string *waits = (guest != other.first) ? owed(other.first) : nullptr;
			if ((nullptr != waits) && (waits->size() > OWED / 2))
			{
				return false;
			}
		}
		return true;
	}

	void Crossing::left(int guest, const std::string &why)
	{
		const Lock mine(lock);
		adapter.lost(guest, why);
		screen.lost(guest, why);
	}

	void Crossing::all_left(const std::string &why)
	{
		const Lock mine(lock);
		for (const auto &guest : guests)
		{
			adapter.lost(guest.first, why);
			screen.lost(guest.first, why);
		}
	}

	void Crossing::update()
	{
		const Lock mine(lock);
		const std::uint64_t now = now_ms();
		for (const auto &guest : guests)
		{
			if ((Door::Adapter == guest.second.door) && (now - guest.second.heard > times.silent))
			{
				adapter.lost(guest.first, "silent"); // its protocol has no other way to notice that a cable was pulled
			}
		}
		ask_when_due();
		adapter.tick(now);
		screen.tick(now);
	}

	void Crossing::tell(int guest, const std::function<std::size_t(const char *, std::size_t)> &how)
	{
		const Lock mine(lock);
		std::string *waits = owed(guest);
		if ((nullptr != waits) && !waits->empty())
		{
			waits->erase(0, how(waits->data(), waits->size()));
		}
	}

	std::vector<std::pair<int, std::string>> Crossing::dismissed()
	{
		const Lock mine(lock);
		std::vector<std::pair<int, std::string>> all = adapter.takeClosing();
		for (auto &one : screen.takeClosing())
		{
			all.push_back(std::move(one));
		}
		for (const auto &one : all)
		{
			guests.erase(one.first);
		}
		return all;
	}
}
