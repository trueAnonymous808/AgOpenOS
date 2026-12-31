// The messages between the boards of a box, on the bus.
#pragma once
#include "panels.hpp"

#include "isobus/isobus/can_internal_control_function.hpp"
#include "isobus/isobus/can_message.hpp"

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

	/// @returns whether it went out
	bool say(std::uint32_t parameterGroup, const Frame &frame, const std::shared_ptr<isobus::InternalControlFunction> &self);
}
