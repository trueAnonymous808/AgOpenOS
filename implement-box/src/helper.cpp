#include "helper.hpp"

#include "isobus/isobus/can_network_manager.hpp"
#include "isobus/utility/system_timing.hpp"

#include <string>

namespace box
{
	Helper::Helper(Board &boardToUse, std::uint8_t number) :
	  board(boardToUse),
	  panel(static_cast<std::uint8_t>(number - 1))
	{
		isobus::NAME name(0);
		name.set_arbitrary_address_capable(true);
		name.set_industry_group(static_cast<std::uint8_t>(isobus::NAME::IndustryGroup::AgriculturalAndForestryEquipment));
		name.set_device_class(0); // it is no implement: the first board is
		name.set_function_code(static_cast<std::uint8_t>(isobus::NAME::Function::MachineControl));
		name.set_ecu_instance(static_cast<std::uint8_t>(number - 1));
		name.set_manufacturer_code(1407);
		name.set_identity_number(board.serial() & 0x1FFFFF);
		self = isobus::CANNetworkManager::CANNetwork.create_internal_control_function(name, 0);

		using Field = isobus::DiagnosticProtocol::ECUIdentificationFields;
		diagnostics = std::make_unique<isobus::DiagnosticProtocol>(self);
		diagnostics->initialize();
		diagnostics->set_ecu_id_field(Field::PartNumber, "IMPLEMENT-BOX");
		diagnostics->set_ecu_id_field(Field::SerialNumber, std::to_string(board.serial()));
		diagnostics->set_ecu_id_field(Field::Location, "Board " + std::to_string(number));
		diagnostics->set_ecu_id_field(Field::ManufacturerName, "Built by its owner");
		diagnostics->set_ecu_id_field(Field::HardwareID, "IMPLEMENT-BOX-1");
		diagnostics->set_software_id_field(0, VERSION);
		diagnostics->set_product_identification_code("IMPLEMENT-BOX");
		diagnostics->set_product_identification_brand("Implement box");
		diagnostics->set_product_identification_model("Implement box");
	}

	Helper::~Helper()
	{
		board.relays(0);
		diagnostics.reset();
		isobus::CANNetworkManager::CANNetwork.deactivate_control_function(self);
	}

	void Helper::update()
	{
		const std::vector<Ear::Heard> heard = ear.take();
		const std::uint32_t now_ms = isobus::SystemTiming::get_timestamp_ms(); // after that, so nothing was heard later than now
		for (const Ear::Heard &order : heard)
		{
			panel.heard(order.frame, order.from, now_ms);
		}
		const bool obey = board.relays(panel.relays(now_ms));
		if (const auto answer = panel.answer(obey, now_ms))
		{
			say(ANSWER, answer.value(), self);
		}
		diagnostics->update();
	}
}
