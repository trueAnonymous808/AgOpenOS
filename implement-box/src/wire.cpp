#include "wire.hpp"

#include "isobus/isobus/can_network_manager.hpp"

#include <algorithm>

namespace box
{
	Ear::Ear(std::uint32_t parameterGroupToHear) :
	  parameterGroup(parameterGroupToHear)
	{
		isobus::CANNetworkManager::CANNetwork.add_global_parameter_group_number_callback(parameterGroup, hear, this);
	}

	Ear::~Ear()
	{
		isobus::CANNetworkManager::CANNetwork.remove_global_parameter_group_number_callback(parameterGroup, hear, this);
	}

	std::vector<Ear::Heard> Ear::take()
	{
		std::vector<Heard> result;
		const std::lock_guard<std::mutex> lock(both);
		result.swap(heard);
		return result;
	}

	void Ear::hear(const isobus::CANMessage &message, void *self)
	{
		Ear &it = *static_cast<Ear *>(self);
		const std::vector<std::uint8_t> &data = message.get_data();
		Heard now = { {}, message.get_identifier().get_source_address() };
		if (data.size() == now.frame.size())
		{
			std::copy(data.begin(), data.end(), now.frame.begin());
			const std::lock_guard<std::mutex> lock(it.both);
			if (it.heard.size() < 32) // a program that hangs does not need the rest
			{
				it.heard.push_back(now);
			}
		}
	}

	bool say(std::uint32_t parameterGroup, const Frame &frame, const std::shared_ptr<isobus::InternalControlFunction> &self)
	{
		return (nullptr != self) && self->get_address_valid() &&
		  isobus::CANNetworkManager::CANNetwork.send_can_message(parameterGroup, frame.data(), static_cast<std::uint32_t>(frame.size()), self, nullptr, isobus::CANIdentifier::CANPriority::Priority3);
	}
}
