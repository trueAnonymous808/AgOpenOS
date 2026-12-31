#include "wire.hpp"

#include "isobus/isobus/can_network_manager.hpp"
#include "isobus/isobus/isobus_virtual_terminal_client.hpp"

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

	namespace
	{
		constexpr auto FROM_TERMINAL = static_cast<std::uint32_t>(isobus::CANLibParameterGroupNumber::VirtualTerminalToECU);
	}

	Unanswered::Unanswered()
	{
		isobus::CANNetworkManager::CANNetwork.add_any_control_function_parameter_group_number_callback(FROM_TERMINAL, hear, this);
	}

	Unanswered::~Unanswered()
	{
		isobus::CANNetworkManager::CANNetwork.remove_any_control_function_parameter_group_number_callback(FROM_TERMINAL, hear, this);
	}

	void Unanswered::one_less()
	{
		int was = count;
		while ((was > 0) && !count.compare_exchange_weak(was, was - 1))
		{
		}
	}

	void Unanswered::hear(const isobus::CANMessage &message, void *self)
	{
		using Function = isobus::VirtualTerminalClient::Function; // an answer has the number of its command
		const auto what = message.get_data().empty() ? Function{ 0 } : static_cast<Function>(message.get_data()[0]);
		if (!message.is_broadcast() && ((Function::HideShowObjectCommand == what) || (Function::ChangeNumericValueCommand == what) || (Function::ChangeActiveMaskCommand == what)))
		{
			static_cast<Unanswered *>(self)->one_less();
		}
	}

	bool say(std::uint32_t parameterGroup, const Frame &frame, const std::shared_ptr<isobus::InternalControlFunction> &self)
	{
		return (nullptr != self) && self->get_address_valid() &&
		  isobus::CANNetworkManager::CANNetwork.send_can_message(parameterGroup, frame.data(), static_cast<std::uint32_t>(frame.size()), self, nullptr, isobus::CANIdentifier::CANPriority::Priority3);
	}
}
