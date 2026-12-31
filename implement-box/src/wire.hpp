// What the box says and hears on the bus beside its base: the other boards of it, and how far the terminal is.
#pragma once
#include "panels.hpp"

#include "isobus/isobus/can_internal_control_function.hpp"
#include "isobus/isobus/can_message.hpp"

#include <atomic>
#include <memory>
#include <mutex>

namespace box
{
	/// Keeps what comes from the thread of the bus, until it is asked
	class Ear
	{
	public:
		struct Heard
		{
			Frame frame;
			std::uint8_t from;
		};
		explicit Ear(std::uint32_t parameterGroup);
		~Ear();
		Ear(const Ear &) = delete;
		Ear &operator=(const Ear &) = delete;

		std::vector<Heard> take();

	private:
		static void hear(const isobus::CANMessage &message, void *self);
		const std::uint32_t parameterGroup;
		std::mutex both;
		std::vector<Heard> heard;
	};

	/// How many commands the terminal has not answered yet. It is given one after the other, and all that wait keep the next one waiting:
	/// a new page, too, when a finger asks for it
	class Unanswered
	{
	public:
		Unanswered();
		~Unanswered();
		Unanswered(const Unanswered &) = delete;
		Unanswered &operator=(const Unanswered &) = delete;

		/// Before it is sent: the answer comes from the thread of the bus
		void one_more() { count++; }
		void one_less();
		void none() { count = 0; }
		bool any() const { return count > 0; }

	private:
		static void hear(const isobus::CANMessage &message, void *self);
		std::atomic<int> count{ 0 };
	};

	/// @returns whether it went out
	bool say(std::uint32_t parameterGroup, const Frame &frame, const std::shared_ptr<isobus::InternalControlFunction> &self);
}
