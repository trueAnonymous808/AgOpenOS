// The program of the second, third and fourth board of a box.
#pragma once
#include "hardware.hpp"
#include "wire.hpp"

#include "isobus/isobus/isobus_diagnostic_protocol.hpp"

namespace box
{
	class Helper
	{
	public:
		/// @param[in] number 2 to 4
		Helper(Board &board, std::uint8_t number);
		~Helper();
		void update();

	private:
		Board &board;
		Panel panel;
		Ear ear{ ORDER };
		std::shared_ptr<isobus::InternalControlFunction> self;
		std::unique_ptr<isobus::DiagnosticProtocol> diagnostics;
	};
}
