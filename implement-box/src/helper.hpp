// The program of every board of a box but the first.
#pragma once
#include "hardware.hpp"
#include "wire.hpp"

#include "isobus/isobus/isobus_diagnostic_protocol.hpp"

#include <vector>

namespace box
{
	class Helper
	{
	public:
		/// @param[in] number 2 to 4: the group of eight that it begins with
		Helper(Board &board, std::uint8_t number);
		~Helper();
		void update();

	private:
		Board &board;
		std::vector<Panel> panels; ///< One for each group
		Ear ear{ ORDER };
		std::shared_ptr<isobus::InternalControlFunction> self;
		std::unique_ptr<isobus::DiagnosticProtocol> diagnostics;
	};
}
